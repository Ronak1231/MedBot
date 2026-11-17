import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
import hashlib

import psycopg
import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pgvector import Vector
from pydantic import BaseModel, Field

from api.database import (
    delete_chat_history,
    load_chat_history,
    save_chat_exchange,
    search_documents,
)
from api.embeddings import embed_text
from api.providers import generate_answer
from api.settings import allowed_origins
from api.sources import search_medlineplus, search_pubmed

load_dotenv()


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Open Health Assistant API",
    description="Evidence-based health information with cited sources.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Chat-Session"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class Source(BaseModel):
    title: str
    source: str
    url: str | None = None
    page: int | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    warnings: list[str]


CHAT_SESSION_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
DIRECT_ANSWER_SIMILARITY_THRESHOLD = 0.82


EMERGENCY_PATTERN = re.compile(
    r"\b(chest pain|can't breathe|cannot breathe|trouble breathing|"
    r"shortness of breath|stroke|face drooping|severe bleeding|"
    r"overdose|poisoning|suicid(?:e|al)|kill myself)\b",
    re.IGNORECASE,
)


def get_chat_session_id(chat_session: str | None = Header(default=None, alias="X-Chat-Session")):
    if not chat_session or not CHAT_SESSION_PATTERN.fullmatch(chat_session):
        raise HTTPException(status_code=401, detail="A valid chat session is required.")
    return hashlib.sha256(chat_session.encode("ascii")).hexdigest()


def persist_chat_exchange(session_id, question, answer, sources, warnings):
    try:
        save_chat_exchange(session_id, question, answer, sources, warnings)
    except Exception:
        logger.exception("Could not save 24-hour chat history")
        warnings.append("Chat history could not be saved.")


def deduplicate_evidence(evidence):
    unique = []
    positions = {}
    for item in evidence:
        key = (item["source"], item.get("url") or item["title"], item.get("page"))
        if key in positions:
            existing = unique[positions[key]]
            existing["content"] = f"{existing['content']} {item['content']}"
            continue
        positions[key] = len(unique)
        unique.append(item.copy())
    return unique


def direct_document_answer(item):
    content = " ".join(item["content"].split())
    excerpt = re.split(r"(?<=[.!?])\s+", content, maxsplit=1)[0]
    if len(excerpt) > 280:
        excerpt = f"{excerpt[:277].rsplit(' ', 1)[0]}..."
    return (
        "A relevant excerpt from the uploaded library:\n\n"
        f"{excerpt}\n\n"
        "This excerpt is general information, not a diagnosis."
    )


def gemini_error_detail(error):
    error_text = str(error).casefold()
    if "gemini_api_key is not configured" in error_text:
        return "The AI answer service is not configured. Please contact the site administrator."

    try:
        status_code = int(getattr(error, "code", 0))
    except (TypeError, ValueError):
        status_code = 0

    invalid_key = "api key" in error_text or "api_key" in error_text
    if status_code in (400, 401, 403) and (invalid_key or status_code in (401, 403)):
        return "The AI provider rejected its API key. Please contact the site administrator."
    if status_code == 429:
        return "The AI provider is rate-limited or out of quota. Please try again later."
    if status_code in (500, 502, 503, 504):
        return "The AI provider is temporarily unavailable. Please try again in a moment."
    return "The AI service could not generate a response. Please try again shortly."


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/chat/history")
def chat_history(session_id: str = Depends(get_chat_session_id)):
    try:
        return {"messages": load_chat_history(session_id)}
    except Exception as error:
        logger.exception("Could not load chat history")
        raise HTTPException(status_code=503, detail="Chat history is temporarily unavailable.") from error


@app.delete("/api/chat/history")
def clear_chat_history(session_id: str = Depends(get_chat_session_id)):
    try:
        deleted = delete_chat_history(session_id)
        return {"deleted_messages": deleted}
    except Exception as error:
        logger.exception("Could not clear chat history")
        raise HTTPException(status_code=503, detail="Chat history could not be cleared.") from error


def contextualize_query(question: str, history: list[dict]) -> str:
    if not history:
        return question

    recent_turns = []
    for msg in history[-4:]:
        role = "User" if msg.get("role") == "user" else "Assistant"
        text = (msg.get("text") or msg.get("content") or "").strip()
        if text:
            recent_turns.append(f"{role}: {text[:150]}")
    if not recent_turns:
        return question

    referential_pattern = re.compile(
        r"\b(it|its|this|that|these|those|them|the condition|the disease|the illness|"
        r"symptoms?|causes?|treatment|cure|treat|prevent(?:ion)?|manage(?:ment)?|medication|"
        r"side effects?|how to|what about|and for|why|does it|can it|is it)\b",
        re.IGNORECASE,
    )
    if len(question.split()) > 10 and not referential_pattern.search(question):
        return question

    if os.getenv("GEMINI_API_KEY"):
        try:
            from api.providers import get_gemini_client
            from api.settings import DEFAULT_GEMINI_MODEL
            from google.genai import types

            history_context = "\n".join(recent_turns)
            prompt = (
                "Given this health discussion history and follow-up question, rewrite the follow-up "
                "into a concise, standalone medical search query that explicitly names the condition, "
                "symptom, or subject being discussed. Output ONLY the standalone search query without explanations or quotes.\n\n"
                f"History:\n{history_context}\n\n"
                f"Follow-up: {question}\n\n"
                "Standalone query:"
            )
            response = get_gemini_client().models.generate_content(
                model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=30,
                ),
            )
            standalone = (response.text or "").strip().strip('"\'')
            if standalone and len(standalone) <= 200:
                logger.info("Contextualized search query from '%s' to '%s'", question, standalone)
                return standalone
        except Exception as e:
            logger.warning("Query contextualization fallback: %s", e)

    last_user_msg = next((m for m in reversed(history) if m.get("role") == "user"), None)
    if last_user_msg:
        prev_text = (last_user_msg.get("text") or last_user_msg.get("content") or "").strip()
        cleaned_prev = re.sub(
            r"^(what (is|are|does)|tell me about|explain|how does)\s+",
            "",
            prev_text,
            flags=re.IGNORECASE,
        ).strip("?. ")
        if cleaned_prev:
            return f"{cleaned_prev} {question}"

    return question


@app.post("/api/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    session_id: str = Depends(get_chat_session_id),
):
    question = payload.message.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Message cannot be blank.")
    if EMERGENCY_PATTERN.search(question):
        answer = (
            "This may be an emergency. Contact your local emergency services "
            "or go to the nearest emergency department now. I can't assess or "
            "treat an emergency through chat."
        )
        warnings = []
        persist_chat_exchange(session_id, question, answer, [], warnings)
        return ChatResponse(
            answer=answer,
            sources=[],
            warnings=warnings,
        )

    history = []
    try:
        history = load_chat_history(session_id)
    except Exception as error:
        logger.debug("Could not load chat history for context: %s", error)
        history = []

    search_query = contextualize_query(question, history)

    try:
        query_embedding = embed_text(search_query)
    except Exception as error:
        logger.exception("Could not create query embedding")
        raise HTTPException(status_code=503, detail="The AI service is temporarily unavailable.") from error

    evidence = []
    document_evidence = []
    warnings = []
    try:
        document_evidence = search_documents(Vector(query_embedding))
        evidence.extend(document_evidence)
    except (RuntimeError, psycopg.Error) as error:
        logger.warning("Neon document search unavailable: %s", error)
        warnings.append("The uploaded medical-book library is temporarily unavailable.")
    except Exception as error:
        logger.exception("Unexpected error while searching Neon")
        raise HTTPException(status_code=503, detail="The document search service failed.") from error

    best_document_match = max(
        document_evidence,
        key=lambda item: float(item.get("similarity") or 0),
        default=None,
    )
    if (
        best_document_match
        and float(best_document_match.get("similarity") or 0) >= DIRECT_ANSWER_SIMILARITY_THRESHOLD
        and not history
    ):
        source = Source(
            title=best_document_match["title"],
            source=best_document_match["source"],
            url=best_document_match.get("url"),
            page=best_document_match.get("page"),
        )
        answer = direct_document_answer(best_document_match)
        persist_chat_exchange(
            session_id,
            question,
            answer,
            [source.model_dump()],
            warnings,
        )
        return ChatResponse(answer=answer, sources=[source], warnings=warnings)

    if not os.getenv("GEMINI_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="The AI answer service is not configured. Please contact the site administrator.",
        )

    searches = {
        "PubMed": search_pubmed,
        "MedlinePlus": search_medlineplus,
    }
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {name: executor.submit(search, search_query) for name, search in searches.items()}
        for name, future in futures.items():
            try:
                evidence.extend(future.result())
            except requests.RequestException as error:
                logger.warning("%s retrieval unavailable: %s", name, error)
                warnings.append(f"{name} could not be reached for this question.")
            except Exception as error:
                logger.exception("Unexpected %s retrieval error", name)
                warnings.append(f"{name} results are temporarily unavailable.")

    if not evidence:
        raise HTTPException(
            status_code=503,
            detail="No reference sources are available right now. Please try again shortly.",
        )
    evidence = deduplicate_evidence(evidence)

    try:
        answer = generate_answer(question, evidence, history=history)
    except Exception as error:
        logger.exception("Could not generate an answer")
        raise HTTPException(status_code=503, detail=gemini_error_detail(error)) from error

    sources = [
        Source(
            title=item["title"],
            source=item["source"],
            url=item.get("url"),
            page=item.get("page"),
        )
        for item in evidence
    ]
    source_data = [source.model_dump() for source in sources]
    persist_chat_exchange(session_id, question, answer, source_data, warnings)
    return ChatResponse(answer=answer, sources=sources, warnings=warnings)
    return ChatResponse(answer=answer, sources=sources, warnings=warnings)

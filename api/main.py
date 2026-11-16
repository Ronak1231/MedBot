import logging
import re
from concurrent.futures import ThreadPoolExecutor
import hmac
import hashlib
import os

import psycopg
import requests
from google.genai import errors
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pgvector import Vector
from pydantic import BaseModel, Field

from api.database import (
    delete_chat_history,
    load_chat_history,
    save_chat_exchange,
    search_documents,
)
from api.ingestion import (
    MAX_UPLOAD_BYTES,
    delete_document,
    index_pdf,
    list_documents,
)
from api.providers import embed_text, generate_answer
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


def require_admin(authorization: str | None = Header(default=None)):
    admin_key = os.getenv("ADMIN_API_KEY", "")
    if not admin_key:
        raise HTTPException(status_code=503, detail="Admin access is not configured.")
    supplied_key = authorization.removeprefix("Bearer ").strip() if authorization else ""
    if not hmac.compare_digest(supplied_key, admin_key):
        raise HTTPException(status_code=401, detail="Admin key is invalid.")


@app.get("/api/admin/documents", dependencies=[Depends(require_admin)])
def admin_list_documents():
    try:
        return {"documents": list_documents()}
    except Exception as error:
        logger.exception("Could not list knowledge-base documents")
        raise HTTPException(status_code=503, detail="The knowledge base is unavailable.") from error


@app.post("/api/admin/documents", dependencies=[Depends(require_admin)])
def admin_upload_document(file: UploadFile = File(...)):
    filename = file.filename or ""
    try:
        pdf_bytes = file.file.read(MAX_UPLOAD_BYTES + 1)
        result = index_pdf(filename, pdf_bytes)
        return result
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except errors.ClientError as error:
        logger.exception("Could not add PDF to knowledge base")
        if error.code == 429:
            raise HTTPException(
                status_code=429,
                detail="Gemini embedding quota is temporarily exhausted. Wait for the retry window, then try the upload again.",
            ) from error
        raise HTTPException(
            status_code=503,
            detail="Could not index this PDF. Check Gemini configuration and Neon connectivity.",
        ) from error
    except Exception as error:
        logger.exception("Could not add PDF to knowledge base")
        raise HTTPException(
            status_code=503,
            detail="Could not index this PDF. Check Gemini configuration and Neon connectivity.",
        ) from error
    finally:
        file.file.close()


@app.delete("/api/admin/documents", dependencies=[Depends(require_admin)])
def admin_delete_document(source: str):
    if not source.strip():
        raise HTTPException(status_code=422, detail="A valid document source is required.")
    try:
        deleted_chunks = delete_document(source)
    except Exception as error:
        logger.exception("Could not delete knowledge-base document")
        raise HTTPException(status_code=503, detail="The knowledge base is unavailable.") from error
    if deleted_chunks == 0:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"deleted_chunks": deleted_chunks}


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

    try:
        query_embedding = embed_text(question, "RETRIEVAL_QUERY")
    except errors.ClientError as error:
        logger.exception("Could not create query embedding")
        if error.code == 429:
            raise HTTPException(
                status_code=429,
                detail="Gemini embedding quota is temporarily exhausted. Wait for the retry window, then try again.",
            ) from error
        raise HTTPException(status_code=503, detail="The AI service is temporarily unavailable.") from error
    except Exception as error:
        logger.exception("Could not create query embedding")
        raise HTTPException(status_code=503, detail="The AI service is temporarily unavailable.") from error

    evidence = []
    warnings = []
    try:
        evidence.extend(search_documents(Vector(query_embedding)))
    except (RuntimeError, psycopg.Error) as error:
        logger.warning("Neon document search unavailable: %s", error)
        warnings.append("The uploaded medical-book library is temporarily unavailable.")
    except Exception as error:
        logger.exception("Unexpected error while searching Neon")
        raise HTTPException(status_code=503, detail="The document search service failed.") from error

    searches = {
        "PubMed": search_pubmed,
        "MedlinePlus": search_medlineplus,
    }
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {name: executor.submit(search, question) for name, search in searches.items()}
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
        answer = generate_answer(question, evidence)
    except Exception as error:
        logger.exception("Could not generate an answer")
        raise HTTPException(status_code=503, detail="The AI service could not generate a response.") from error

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

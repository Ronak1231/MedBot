import hashlib
import io
import logging
import re
from pathlib import PureWindowsPath

from pgvector import Vector
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from api.database import connect, ensure_schema
from api.providers import embed_texts


logger = logging.getLogger(__name__)
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180
EMBED_BATCH_SIZE = 32
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 1000
MAX_DOCUMENT_CHUNKS = 5000


def split_text(text):
    normalized = " ".join(text.split())
    chunks = []
    start = 0
    while start < len(normalized):
        end = min(start + CHUNK_SIZE, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(normalized):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def prepare_pdf(filename, pdf_bytes, source_identifier=None):
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Choose a PDF file.")
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("PDF must be 20 MB or smaller.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("This file does not look like a PDF.")

    safe_filename = PureWindowsPath(filename.replace("/", "\\")).name
    safe_filename = re.sub(r"[^\w .()\-]", "_", safe_filename).strip(" .")[:180]
    if not safe_filename:
        raise ValueError("The PDF needs a valid filename.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("Password-protected PDFs are not supported.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError(f"PDF must have {MAX_PDF_PAGES} pages or fewer.")
        title = (
            (reader.metadata.title or "").strip()
            if reader.metadata
            else ""
        ) or safe_filename[:-4]
        document_id = hashlib.sha256(pdf_bytes).hexdigest()[:12]
        source = source_identifier or f"{safe_filename} · {document_id}"
        chunks = []
        for page_number, page in enumerate(reader.pages, start=1):
            for content in split_text(page.extract_text() or ""):
                chunk_hash = hashlib.sha256(
                    f"{source}:{page_number}:{content}".encode("utf-8")
                ).hexdigest()
                chunks.append(
                    {
                        "chunk_hash": chunk_hash,
                        "title": title,
                        "content": content,
                        "source": source,
                        "page": page_number,
                    }
                )
                if len(chunks) > MAX_DOCUMENT_CHUNKS:
                    raise ValueError(
                        f"PDF creates too many text chunks (limit {MAX_DOCUMENT_CHUNKS})."
                    )
    except ValueError:
        raise
    except (PdfReadError, OSError) as error:
        raise ValueError("The PDF could not be read. Try a non-password-protected PDF.") from error

    if not chunks:
        raise ValueError("No selectable text was found. Scanned PDFs need OCR before upload.")
    return title, source, len(reader.pages), chunks


def index_pdf(filename, pdf_bytes, source_identifier=None):
    title, source, page_count, chunks = prepare_pdf(filename, pdf_bytes, source_identifier)
    with connect() as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT chunk_hash FROM medical_documents WHERE chunk_hash = ANY(%s)",
                ([chunk["chunk_hash"] for chunk in chunks],),
            )
            existing_hashes = {row[0] for row in cursor.fetchall()}

        pending = [chunk for chunk in chunks if chunk["chunk_hash"] not in existing_hashes]
        for offset in range(0, len(pending), EMBED_BATCH_SIZE):
            batch = pending[offset:offset + EMBED_BATCH_SIZE]
            embeddings = embed_texts(
                [chunk["content"] for chunk in batch],
                "RETRIEVAL_DOCUMENT",
            )
            with connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO medical_documents
                        (chunk_hash, title, content, source, url, page, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (chunk_hash) DO NOTHING
                    """,
                    (
                        (
                            chunk["chunk_hash"],
                            chunk["title"],
                            chunk["content"],
                            chunk["source"],
                            None,
                            chunk["page"],
                            Vector(embedding),
                        )
                        for chunk, embedding in zip(batch, embeddings)
                    ),
                )
        return {
            "title": title,
            "source": source,
            "pages": page_count,
            "chunks_added": len(pending),
            "chunks_skipped": len(chunks) - len(pending),
        }


def list_documents():
    with connect() as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT source, MIN(title), COUNT(*), COUNT(DISTINCT page),
                       MIN(created_at), MAX(created_at)
                FROM medical_documents
                GROUP BY source
                ORDER BY MIN(created_at), source
                """
            )
            return [
                {
                    "source": row[0],
                    "title": row[1],
                    "chunks": row[2],
                    "pages": row[3],
                    "added_at": row[4],
                    "updated_at": row[5],
                }
                for row in cursor.fetchall()
            ]


def delete_document(source):
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM medical_documents WHERE source = %s",
                (source,),
            )
            return cursor.rowcount

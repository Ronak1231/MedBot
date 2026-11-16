import os

import psycopg
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from api.settings import VECTOR_DIMENSION


def connect():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured.")
    connection = psycopg.connect(database_url, connect_timeout=8)
    with connection.cursor() as cursor:
        cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
    connection.commit()
    register_vector(connection)
    return connection


def _ensure_embedding_dimension(cursor):
    cursor.execute(
        """
        SELECT format_type(attribute.atttypid, attribute.atttypmod)
        FROM pg_attribute AS attribute
        WHERE attribute.attrelid = 'medical_documents'::regclass
          AND attribute.attname = 'embedding'
          AND NOT attribute.attisdropped
        """
    )
    row = cursor.fetchone()
    expected_type = f"vector({VECTOR_DIMENSION})"
    if not row or row[0] == expected_type:
        return

    cursor.execute("SELECT EXISTS (SELECT 1 FROM medical_documents LIMIT 1)")
    if cursor.fetchone()[0]:
        raise RuntimeError(
            "The knowledge base contains embeddings from a different model. "
            "Delete its indexed documents and upload them again to change models."
        )

    cursor.execute("DROP INDEX IF EXISTS medical_documents_embedding_idx")
    cursor.execute(
        f"""
        ALTER TABLE medical_documents
        ALTER COLUMN embedding TYPE vector({VECTOR_DIMENSION})
        USING embedding::vector({VECTOR_DIMENSION})
        """
    )


def ensure_schema(connection):
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            CREATE TABLE IF NOT EXISTS medical_documents (
                id BIGSERIAL PRIMARY KEY,
                chunk_hash TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                source TEXT NOT NULL,
                url TEXT,
                page INTEGER,
                embedding vector({VECTOR_DIMENSION}) NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        _ensure_embedding_dimension(cursor)
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS medical_documents_embedding_idx
            ON medical_documents USING hnsw (embedding vector_cosine_ops)
            """
        )
        _create_chat_history_schema(cursor)
    connection.commit()


def _create_chat_history_schema(cursor):
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS chat_messages (
            id BIGSERIAL PRIMARY KEY,
            session_id TEXT NOT NULL CHECK (session_id ~ '^[0-9a-f]{64}$'),
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            sources JSONB NOT NULL DEFAULT '[]'::jsonb,
            warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS chat_messages_session_created_idx
        ON chat_messages (session_id, created_at, id)
        """
    )
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS chat_messages_expiry_idx
        ON chat_messages (created_at)
        """
    )


def _delete_expired_chat_messages(cursor):
    cursor.execute(
        "DELETE FROM chat_messages WHERE created_at <= NOW() - INTERVAL '24 hours'"
    )
    return cursor.rowcount


def load_chat_history(session_id):
    with connect() as connection:
        with connection.cursor() as cursor:
            _create_chat_history_schema(cursor)
            _delete_expired_chat_messages(cursor)
            cursor.execute(
                """
                SELECT role, content, sources, warnings, created_at
                FROM chat_messages
                WHERE session_id = %s
                  AND created_at > NOW() - INTERVAL '24 hours'
                ORDER BY id
                """,
                (session_id,),
            )
            return [
                {
                    "role": row[0],
                    "text": row[1],
                    "sources": row[2],
                    "warnings": row[3],
                    "created_at": row[4].isoformat(),
                }
                for row in cursor.fetchall()
            ]


def save_chat_exchange(session_id, question, answer, sources, warnings):
    with connect() as connection:
        with connection.cursor() as cursor:
            _create_chat_history_schema(cursor)
            _delete_expired_chat_messages(cursor)
            cursor.executemany(
                """
                INSERT INTO chat_messages (session_id, role, content, sources, warnings)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    (session_id, "user", question, Jsonb([]), Jsonb([])),
                    (session_id, "assistant", answer, Jsonb(sources), Jsonb(warnings)),
                ),
            )


def delete_chat_history(session_id):
    with connect() as connection:
        with connection.cursor() as cursor:
            _create_chat_history_schema(cursor)
            cursor.execute(
                "DELETE FROM chat_messages WHERE session_id = %s",
                (session_id,),
            )
            return cursor.rowcount


def cleanup_expired_chat_messages():
    with connect() as connection:
        with connection.cursor() as cursor:
            _create_chat_history_schema(cursor)
            deleted = _delete_expired_chat_messages(cursor)
            return deleted


def search_documents(embedding, limit=4):
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT title, content, source, url, page,
                       1 - (embedding <=> %s) AS similarity
                FROM medical_documents
                ORDER BY embedding <=> %s
                LIMIT %s
                """,
                (embedding, embedding, limit),
            )
            return [
                {
                    "title": row[0],
                    "content": row[1],
                    "source": row[2],
                    "url": row[3],
                    "page": row[4],
                    "similarity": float(row[5]),
                }
                for row in cursor.fetchall()
            ]

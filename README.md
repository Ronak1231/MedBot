# Clarity — Open Health Assistant

An educational health-information chatbot built around cited retrieval, not a medical diagnosis. It combines the existing PDF library with live search from PubMed and MedlinePlus, then drafts a concise answer using Gemini.

## What changed

- **Multiple sources:** the PDFs in `Data/` are indexed in Neon Postgres with pgvector. PubMed and MedlinePlus are searched live for each question.
- **Cited answers:** retrieved references are returned beside the answer, including links to PubMed/MedlinePlus and page numbers for the book.
- **Modern UI:** responsive React/Vite chat with animated states, source cards, suggested questions, keyboard-friendly controls, and reduced-motion support. The uploaded document provided UI/animation project references, not a screen mockup.
- **Separate deployments:** React is deployed on Vercel; the FastAPI service and ingestion job use Render; Neon stores the PDF chunks and embeddings.
- **24-hour chat history:** the current browser's anonymous session history is saved in Neon, restored on reload, and expires after 24 hours. An hourly GitHub Actions job physically deletes expired rows; expired messages are also deleted during history/chat requests.

## Architecture

```text
Vercel React app ── HTTPS /api/chat ──> Render FastAPI
                                             ├── Local FastEmbed embeddings + Gemini response generation
                                             ├── Neon Postgres / pgvector (Data/*.pdf)
                                             ├── Neon Postgres / chat_messages (24-hour history)
                                             ├── PubMed E-utilities
                                             └── MedlinePlus Web Service
GitHub Actions ── hourly expired-chat cleanup ──> Neon
```

The old Flask/Pinecone examples remain in the repository as legacy experiments. The deployable API is `api/main.py`; do not start `app.py` for the new app.

## Run locally

Requirements: Python 3.11+, Node.js 20+, a Gemini API key, and a Neon Postgres database with pgvector available. The local embedding model downloads the first time it is used; first startup or first chat can take longer.

1. Create a Neon project and copy its connection string (use SSL). Create a `.env` from `.env.example` and set `GEMINI_API_KEY`, `DATABASE_URL`, and a long random `ADMIN_API_KEY`. Keep `.env` private.
2. From the project root:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements-api.txt
   python scripts/ingest_documents.py
   uvicorn api.main:app --reload
   ```

   The API health check is at `http://localhost:8000/health`. PDF indexing also creates the pgvector extension/table/index. To index the bundled PDFs from the command line, run `python scripts/ingest_documents.py` in another terminal. The command skips existing chunks.

3. In a second terminal:

   ```powershell
   cd frontend
   Copy-Item .env.example .env.local
   npm install
   npm run dev
   ```

   Open the Vite URL (usually `http://localhost:5173`). The admin console is protected by `ADMIN_API_KEY` from `.env`.

## Chat history and retention

Chat messages, assistant replies, cited sources, and warnings are stored in Neon Postgres in the separate `chat_messages` table. Browser sessions are anonymous: a random per-browser token is kept in local storage, while only its SHA-256 hash is saved in Neon. There are no user accounts, so history belongs to that browser. **New conversation** clears the current session from Neon and starts a fresh one.

History queries immediately exclude messages older than 24 hours, and API requests delete expired rows as they run. The `.github/workflows/cleanup-chat-history.yml` workflow also physically purges expired messages hourly. GitHub scheduled workflows can be delayed; therefore a row may remain in the database briefly after its 24-hour visibility window. To enable the scheduled cleanup, push the workflow to the repository's default branch and add a repository Actions secret named `DATABASE_URL` with the Neon connection string. You can manually run the workflow from GitHub Actions. If you skip this setup, expired messages are still hidden after 24 hours and removed the next time the API handles history or chat.

Do not use this feature for patient records or sensitive medical information. Anyone with access to the browser profile can see its history until it expires or is cleared.

## Knowledge-base admin console

The chat's **Knowledge base** button opens a separate admin screen. Enter the `ADMIN_API_KEY` configured for the API, select a PDF, and choose **Upload & index**. The protected admin API extracts the PDF text, splits it into chunks, generates local embeddings, and saves the chunks and vectors in Neon. Chat questions use the same local model for retrieval; Gemini is used only to generate the answer. The original uploaded PDF is discarded; Render's temporary filesystem is not used as storage. The admin screen can list indexed files and remove a file's chunks from Neon.

Uploads currently support non-encrypted, text-selectable PDFs up to 20 MB, 1,000 pages, and 5,000 extracted text chunks. Scanned PDFs require OCR beforehand. Re-uploading the exact same file skips already-indexed chunks. Local embedding avoids Gemini embedding request quotas, though indexing uses Render CPU and can take a few minutes for large PDFs. `ADMIN_API_KEY` must be a long, unique secret. Admin access is shared-secret access, not individual accounts: only give it to trusted administrators, don't place it in frontend environment variables or screenshots, and rotate it in Render if it's exposed. The key stays in the admin tab's memory and is sent only to the API. This admin tool is for a demo knowledge base, not patient records or PHI.

Embeddings and extracted text live in **Neon Postgres** (the `medical_documents` table with 384-dimensional pgvector embeddings from `BAAI/bge-small-en-v1.5`). Render runs the API and performs embedding inference; Vercel serves the UI. Neither is the knowledge-base storage.

If the database already contains 768-dimensional Gemini embeddings, delete the old indexed PDFs and re-upload them after deploying this change. The API automatically changes an empty table to the new dimension, but deliberately refuses to discard existing vectors.

## Free deployment guide

The free plans and AI quotas can change and may include usage limits, cold starts, or sleep. Check current provider terms before relying on them.

### 1. Neon

1. Create a Neon project and database.
2. Copy the pooled or direct Postgres connection string, with SSL enabled. Keep the connection string private.

### 2. Render API

1. Create a Gemini API key for the model. Create a long, random admin key (for example, generate one locally with Python: `python -c "import secrets; print(secrets.token_urlsafe(32))"`).
2. In Render, create a Web Service from this repository at the **repository root**; `render.yaml` supplies the build/start commands.
3. In the Render service's environment, set `GEMINI_API_KEY`, `DATABASE_URL`, and `ADMIN_API_KEY`. `GEMINI_MODEL` defaults to `gemini-3.8-flash`. For the first deploy, set `FRONTEND_ORIGINS` to `http://localhost:5173` for local testing.
4. Deploy. Confirm `https://<your-render-service>.onrender.com/health` returns `{"status":"ok"}`.

### 3. Vercel frontend

1. Import the repository in Vercel and set the project root to `frontend`.
2. Set `VITE_API_URL` to the Render service origin, such as `https://<your-render-service>.onrender.com`.
3. Deploy. In Render, update `FRONTEND_ORIGINS` to the exact Vercel origin (no trailing slash), then redeploy the API. For local UI testing, use `http://localhost:5173` as an additional comma-separated origin.

`frontend/vercel.json` configures the Vite build. The browser calls the Render API directly, so the CORS origin must match the deployed frontend exactly.

### 4. Enable scheduled 24-hour cleanup

1. Push `.github/workflows/cleanup-chat-history.yml` to the default branch of the GitHub repository connected to Render and Vercel.
2. In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**. Name it `DATABASE_URL` and use the same Neon connection string configured in Render.
3. Open **Actions → Clean up expired chat history**, enable workflows if prompted, then use **Run workflow** to test. After that it runs hourly. The API also removes expired rows during chat/history requests, and never returns messages older than 24 hours. GitHub scheduled jobs can be delayed, so physical deletion can occur shortly after the 24-hour visibility window. Without the GitHub secret, rows still expire from the UI at 24 hours and are physically removed on later API requests.

### 5. Add the bundled book and test the public demo

1. Open your Vercel site and choose **Knowledge base**.
2. Enter the Render `ADMIN_API_KEY` when prompted. Select `Data/Medical_book.pdf` from your local checkout and upload it. Stay on the page until indexing finishes. This initializes the Neon vector table and indexes the book; you don't need to run the CLI ingestion script as well.
3. Ask a general, non-personal health question in the chat and check that the answer includes source cards.
4. Share only the public Vercel site with demo users. **Never share the admin key or the Render admin/API controls.** Do not solicit real patient details. Public demos can incur Gemini usage; set provider billing/quotas and usage alerts where available.

Additional authorized PDFs can be added later via **Knowledge base → Upload & index**. Delete a document from that screen to remove its extracted passages and vectors from Neon.

## API

`POST /api/chat` stores successful exchanges and requires the frontend's `X-Chat-Session` header. The React app creates and manages this opaque per-browser token. `GET /api/chat/history` restores that session's unexpired messages; `DELETE /api/chat/history` clears them. Admin-only document operations:

```json
{"message":"What can help with seasonal allergies?"}
```

Returns an answer, a list of cited sources, and any source availability warnings. Inputs are limited to 2,000 characters. `/health` is intended for service health checks.

The admin API uses `Authorization: Bearer <ADMIN_API_KEY>`:

- `GET /api/admin/documents` — list indexed PDFs.
- `POST /api/admin/documents` — multipart upload with field `file`.
- `DELETE /api/admin/documents?source=<document source>` — remove one PDF's chunks.

## Safety and privacy limits

- This is an **educational prototype**, not a clinical decision system, diagnostic tool, or emergency service. It can be wrong or incomplete; confirm important decisions with a licensed clinician.
- The app stores chat history in Neon for up to 24 hours and sends questions to Google Gemini and public NLM services. Their terms and data practices apply. Never enter patient records, names, contact details, or other PHI.
- The emergency response is a simple keyword guard, not reliable emergency detection. If someone may be in immediate danger, contact local emergency services.
- Before real-world clinical use, obtain qualified clinical, privacy, security, and legal review; establish a compliant model/provider agreement and appropriate access controls, monitoring, rate limits, and incident handling. Free hosting and free API tiers are not a production healthcare-compliance guarantee.
- Verify that you have the right to redistribute and embed the PDF before using the book outside your own development.

## Legacy files

`app.py`, `app_OpenAI.py`, `Gemini/`, `store_index.py`, and `Gemini/store_index.py` are the original Pinecone/Flask experiments. The new deployment does not require Pinecone, a downloaded Llama model, or the legacy `requirements.txt`.

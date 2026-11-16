import { useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Database,
  FileText,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

async function apiRequest(path, token, options = {}) {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...options.headers,
    },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "The request could not be completed.");
  return body;
}

function formatDate(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

export default function AdminConsole({ onBack }) {
  const [keyInput, setKeyInput] = useState("");
  const [token, setToken] = useState("");
  const [documents, setDocuments] = useState([]);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadDocuments(adminToken = token) {
    setError("");
    setBusy(true);
    try {
      const result = await apiRequest("/api/admin/documents", adminToken);
      setDocuments(result.documents);
      setToken(adminToken);
      setKeyInput("");
      setNotice("");
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function uploadDocument(event) {
    event.preventDefault();
    if (!file || !token || busy) return;
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await apiRequest("/api/admin/documents", token, { method: "POST", body });
      setNotice(`${result.title} added: ${result.chunks_added} new text chunks from ${result.pages} pages.`);
      setFile(null);
      form.reset();
      const updated = await apiRequest("/api/admin/documents", token);
      setDocuments(updated.documents);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeDocument(document) {
    if (busy || !window.confirm(`Remove "${document.title}" from the searchable knowledge base? This cannot be undone.`)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await apiRequest(
        `/api/admin/documents?source=${encodeURIComponent(document.source)}`,
        token,
        { method: "DELETE" },
      );
      setDocuments((current) => current.filter((item) => item.source !== document.source));
      setNotice(`Removed ${result.deleted_chunks} chunks for ${document.title}.`);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="admin-screen">
      <header className="admin-topbar">
        <button className="admin-back" onClick={onBack}><ArrowLeft size={17} /> Back to chat</button>
        <a className="brand admin-brand" href="#" onClick={(event) => event.preventDefault()}>
          <span className="brand-icon"><Database size={18} /></span>
          <span>knowledge base<span className="brand-period">.</span></span>
        </a>
        {token ? (
          <button className="admin-lock" onClick={() => { setToken(""); setDocuments([]); setNotice(""); setError(""); }}>
            <LockKeyhole size={15} /> Lock
          </button>
        ) : <span className="admin-top-spacer" />}
      </header>

      <section className="admin-content">
        <div className="admin-heading">
          <div className="admin-heading-icon"><Database size={19} /></div>
          <div className="admin-kicker">PRIVATE ADMIN TOOLS</div>
          <h1>Manage your knowledge base</h1>
          <p>Upload trusted, text-based PDFs. Their extracted passages and embeddings are stored in Neon and used to find relevant evidence.</p>
        </div>

        {!token ? (
          <form
            className="admin-card admin-auth-card"
            onSubmit={(event) => { event.preventDefault(); if (keyInput.trim()) loadDocuments(keyInput.trim()); }}
          >
            <div className="admin-card-icon"><KeyRound size={18} /></div>
            <h2>Admin access</h2>
            <p>Enter the <code>ADMIN_API_KEY</code> configured on your API service. It stays in memory in this tab and is sent only to that API.</p>
            <label htmlFor="admin-key">Admin API key</label>
            <input id="admin-key" type="password" autoComplete="current-password" value={keyInput} onChange={(event) => setKeyInput(event.target.value)} placeholder="Paste your admin key" required />
            <button className="admin-primary" type="submit" disabled={busy || !keyInput.trim()}>
              {busy ? <LoaderCircle className="spin" size={16} /> : <LockKeyhole size={16} />} Connect securely
            </button>
          </form>
        ) : (
          <>
            <form className="admin-card upload-card" onSubmit={uploadDocument}>
              <div className="upload-title">
                <div className="admin-card-icon"><Upload size={18} /></div>
                <div><h2>Add a PDF</h2><p>Embeddings are generated automatically after upload.</p></div>
              </div>
              <label className={`drop-zone ${file ? "drop-zone-selected" : ""}`}>
                <input type="file" accept=".pdf,application/pdf" onChange={(event) => setFile(event.target.files?.[0] || null)} />
                <span className="drop-icon"><FileText size={22} /></span>
                <strong>{file ? file.name : "Choose a PDF to upload"}</strong>
                <small>{file ? `${(file.size / (1024 * 1024)).toFixed(1)} MB · click to change` : "Text-based PDFs · up to 20 MB · 1,000 pages"}</small>
              </label>
              <div className="upload-actions">
                <p><ShieldCheck size={14} /> Original files are discarded after indexing.</p>
                <button className="admin-primary" type="submit" disabled={!file || busy}>
                  {busy ? <LoaderCircle className="spin" size={16} /> : <Upload size={16} />} {busy ? "Indexing…" : "Upload & index"}
                </button>
              </div>
              <div className="admin-hint">Scanned/image-only and password-protected PDFs are not supported. Use documents you have permission to process.</div>
            </form>

            <section className="admin-card documents-card">
              <div className="documents-heading">
                <div><h2>Indexed documents</h2><p>{documents.length} {documents.length === 1 ? "document" : "documents"} in Neon</p></div>
                <button className="icon-button refresh-button" disabled={busy} onClick={() => loadDocuments()} aria-label="Refresh document list"><RefreshCw className={busy ? "spin" : ""} size={16} /></button>
              </div>
              {documents.length === 0 ? (
                <div className="empty-documents"><Database size={23} /><span>No PDFs indexed yet. Add one above.</span></div>
              ) : (
                <div className="document-list">
                  {documents.map((document) => (
                    <article className="document-row" key={document.source}>
                      <div className="document-icon"><FileText size={17} /></div>
                      <div className="document-info"><strong>{document.title}</strong><small>{document.source}</small><span>{document.chunks} chunks · {document.pages} text pages · added {formatDate(document.added_at)}</span></div>
                      <button className="delete-document" onClick={() => removeDocument(document)} disabled={busy} aria-label={`Remove ${document.title}`} title="Remove document"><Trash2 size={16} /></button>
                    </article>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {(error || notice) && (
          <div className={`admin-feedback ${error ? "admin-error" : "admin-success"}`} role={error ? "alert" : "status"}>
            {error ? <LockKeyhole size={15} /> : <CheckCircle2 size={15} />}
            <span>{error || notice}</span>
            <button onClick={() => { setError(""); setNotice(""); }} aria-label="Dismiss message">×</button>
          </div>
        )}
        <p className="admin-disclaimer">Demo use only. Only upload sources you are allowed to use. This tool is not for patient records or protected health information.</p>
      </section>
    </main>
  );
}

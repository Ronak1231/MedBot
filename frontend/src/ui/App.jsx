import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  AlertCircle,
  BookOpen,
  Check,
  ExternalLink,
  HeartPulse,
  MessageSquare,
  Menu,
  Plus,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  X,
} from "lucide-react";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
const CHAT_SESSION_KEY = "clarity-chat-session";
const CHAT_SESSIONS_KEY = "clarity-recent-chat-sessions";
const CHAT_SESSION_PATTERN = /^[A-Za-z0-9_-]{43}$/;
const CHAT_HISTORY_RETENTION_MS = 24 * 60 * 60 * 1000;
const API_WAKE_TIMEOUT_MS = 3 * 60 * 1000;
const suggestions = [
  "What can help with seasonal allergies?",
  "How does blood pressure work?",
  "What should I know about vitamin D?",
];

function createChatSession() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

function getChatSession() {
  try {
    const saved = localStorage.getItem(CHAT_SESSION_KEY);
    if (saved && CHAT_SESSION_PATTERN.test(saved)) return saved;
  } catch {
    return createChatSession();
  }
  const session = createChatSession();
  try {
    localStorage.setItem(CHAT_SESSION_KEY, session);
  } catch {
    return session;
  }
  return session;
}

function saveChatSession(session) {
  try {
    localStorage.setItem(CHAT_SESSION_KEY, session);
  } catch {
    return false;
  }
  return true;
}

function getRecentChatSessions() {
  try {
    const stored = JSON.parse(localStorage.getItem(CHAT_SESSIONS_KEY) || "[]");
    const cutoff = Date.now() - CHAT_HISTORY_RETENTION_MS;
    if (!Array.isArray(stored)) return [];
    return stored
      .filter((chat) => (
        chat
        && CHAT_SESSION_PATTERN.test(chat.sessionId)
        && typeof chat.title === "string"
        && Date.parse(chat.updatedAt) > cutoff
      ))
      .sort((left, right) => Date.parse(right.updatedAt) - Date.parse(left.updatedAt));
  } catch {
    return [];
  }
}

function saveRecentChatSessions(sessions) {
  try {
    localStorage.setItem(CHAT_SESSIONS_KEY, JSON.stringify(sessions));
    return true;
  } catch {
    return false;
  }
}

function updateRecentChatSessions(sessions, sessionId, messages) {
  const firstUserMessage = messages.find((message) => message.role === "user");
  if (!firstUserMessage?.text) return sessions;

  const latestMessage = messages[messages.length - 1];
  const text = firstUserMessage.text.trim().replace(/\s+/g, " ");
  const title = text.length > 48 ? `${text.slice(0, 47)}…` : text;
  const updatedAt = latestMessage?.created_at || new Date().toISOString();
  return [
    { sessionId, title, updatedAt },
    ...sessions.filter((chat) => chat.sessionId !== sessionId),
  ]
    .filter((chat) => Date.parse(chat.updatedAt) > Date.now() - CHAT_HISTORY_RETENTION_MS)
    .sort((left, right) => Date.parse(right.updatedAt) - Date.parse(left.updatedAt));
}

function formatElapsedTime(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

async function waitForApiReady(onWaiting) {
  const deadline = Date.now() + API_WAKE_TIMEOUT_MS;
  while (Date.now() < deadline) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10_000);
    let response;
    try {
      response = await fetch(`${API_URL}/health`, { signal: controller.signal });
    } catch {
      // If the probe is blocked by the browser, try the actual chat request instead.
      return;
    } finally {
      window.clearTimeout(timeout);
    }

    if (response?.ok) return;
    if (response && response.status < 500) {
      throw new Error(`The assistant health check returned ${response.status}. Please contact the site administrator.`);
    }
    onWaiting();
    if (Date.now() >= deadline) break;
    await new Promise((resolve) => window.setTimeout(resolve, 2000));
  }
  throw new Error("The assistant is taking longer than usual to wake up. Please try again shortly.");
}

function Message({ message }) {
  return (
    <article className={`message-row ${message.role}`}>
      {message.role === "assistant" && (
        <div className="message-mark" aria-hidden="true"><HeartPulse size={17} /></div>
      )}
      <div className="message-content">
        <div className="message-bubble">
          {message.role === "assistant" && <div className="answer-label"><Sparkles size={13} /> Health guide</div>}
          {message.role === "assistant" ? <FormattedText text={message.text} /> : <p>{message.text}</p>}
        </div>
        {message.warnings?.map((warning) => (
          <p className="source-warning" key={warning}>{warning}</p>
        ))}
        {message.sources?.length > 0 && (
          <div className="citations">
            <div className="citations-title"><BookOpen size={13} /> Sources</div>
            <div className="citation-list">
              {message.sources.map((source, index) => (
                <a
                  className="citation"
                  href={source.url || undefined}
                  key={`${source.source}-${source.title}-${index}`}
                  rel="noreferrer"
                  target="_blank"
                >
                  <span className="citation-number">{index + 1}</span>
                  <span><strong>{source.source}</strong><small>{source.title}{source.page ? ` · p. ${source.page}` : ""}</small></span>
                  {source.url && <ExternalLink size={13} />}
                </a>
              ))}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}

function formatInlineText(text) {
  const parts = [];
  const emphasisPattern = /\*\*(.+?)\*\*|\*([^*\n]+?)\*/g;
  let lastIndex = 0;
  let match;

  while ((match = emphasisPattern.exec(text)) !== null) {
    if (match.index > lastIndex) parts.push(text.slice(lastIndex, match.index));
    parts.push(<strong key={`emphasis-${match.index}`}>{match[1] ?? match[2]}</strong>);
    lastIndex = emphasisPattern.lastIndex;
  }

  if (lastIndex < text.length) parts.push(text.slice(lastIndex));
  return parts;
}

function FormattedText({ text }) {
  const blocks = [];
  const paragraphs = [];
  let listItems = [];

  const flushParagraph = () => {
    if (paragraphs.length) {
      blocks.push({ type: "paragraph", text: paragraphs.join("\n") });
      paragraphs.length = 0;
    }
  };
  const flushList = () => {
    if (listItems.length) {
      blocks.push({ type: "list", items: listItems });
      listItems = [];
    }
  };

  for (const line of String(text ?? "").split(/\r?\n/)) {
    const bullet = line.match(/^\s*[*+-]\s+(.+)$/);
    if (bullet) {
      flushParagraph();
      listItems.push(bullet[1].trim());
    } else if (!line.trim()) {
      flushParagraph();
      flushList();
    } else {
      flushList();
      paragraphs.push(line);
    }
  }
  flushParagraph();
  flushList();

  return (
    <div className="formatted-message">
      {blocks.map((block, index) => block.type === "list" ? (
        <ul key={`list-${index}`}>
          {block.items.map((item, itemIndex) => (
            <li key={`item-${itemIndex}`}>{formatInlineText(item)}</li>
          ))}
        </ul>
      ) : (
        <p key={`paragraph-${index}`}>{formatInlineText(block.text)}</p>
      ))}
    </div>
  );
}

export default function App() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [isWakingApi, setIsWakingApi] = useState(false);
  const [loadingStartedAt, setLoadingStartedAt] = useState(null);
  const [loadingElapsedSeconds, setLoadingElapsedSeconds] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [showScroll, setShowScroll] = useState(false);
  const [recentChats, setRecentChats] = useState(getRecentChatSessions);
  const [chatSession, setChatSession] = useState(getChatSession);
  const feedRef = useRef(null);
  const inputRef = useRef(null);
  const hasLocalMessagesRef = useRef(false);

  useEffect(() => {
    saveRecentChatSessions(recentChats);
  }, [recentChats]);

  useEffect(() => {
    let active = true;
    hasLocalMessagesRef.current = false;
    fetch(`${API_URL}/api/chat/history`, {
      headers: { "X-Chat-Session": chatSession },
    })
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          if (response.status >= 500) {
            if (active) setIsWakingApi(true);
            return;
          }
          throw new Error(data.detail || "Could not load chat history.");
        }
        if (active && !hasLocalMessagesRef.current) {
          const history = data.messages || [];
          setMessages(history);
          if (history.length) {
            setRecentChats((current) => updateRecentChatSessions(current, chatSession, history));
          }
          setIsWakingApi(false);
        }
      })
      .catch((requestError) => {
        if (active && requestError instanceof TypeError) {
          setIsWakingApi(true);
        } else if (active && requestError.name !== "AbortError") {
          setError(requestError.message || "Could not load your recent chat.");
        }
      });
    return () => { active = false; };
  }, [chatSession]);

  useEffect(() => {
    if (!loadingStartedAt) return undefined;
    const updateElapsed = () => {
      setLoadingElapsedSeconds(Math.floor((Date.now() - loadingStartedAt) / 1000));
    };
    updateElapsed();
    const timer = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(timer);
  }, [loadingStartedAt]);

  useEffect(() => {
    const feed = feedRef.current;
    if (!feed) return;
    if (!messages.length && !loading) {
      feed.scrollTo({ top: 0, behavior: "auto" });
      return;
    }
    feed.scrollTo({ top: feed.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    const expireOldMessages = () => {
      const cutoff = Date.now() - CHAT_HISTORY_RETENTION_MS;
      setMessages((current) => current.filter(
        (message) => !message.created_at || Date.parse(message.created_at) > cutoff,
      ));
      setRecentChats((current) => current.filter((chat) => Date.parse(chat.updatedAt) > cutoff));
    };
    const timer = window.setInterval(expireOldMessages, 60_000);
    return () => window.clearInterval(timer);
  }, []);

  function startNewChat() {
    const nextSession = createChatSession();
    saveChatSession(nextSession);
    setChatSession(nextSession);
    setMessages([]);
    hasLocalMessagesRef.current = true;
    setInput("");
    setError("");
    setIsWakingApi(false);
    setSidebarOpen(false);
    inputRef.current?.focus();
  }

  function openRecentChat(sessionId) {
    if (sessionId === chatSession) {
      setSidebarOpen(false);
      return;
    }
    setChatSession(sessionId);
    setMessages([]);
    hasLocalMessagesRef.current = false;
    setInput("");
    setError("");
    setIsWakingApi(false);
    setSidebarOpen(false);
    inputRef.current?.focus();
  }

  async function sendMessage(message = input) {
    const content = message.trim();
    if (!content || loading) return;
    setError("");
    setInput("");
    setLoading(true);
    setLoadingStartedAt(Date.now());
    setLoadingElapsedSeconds(0);
    setIsWakingApi(true);
    hasLocalMessagesRef.current = true;
    const userMessage = { role: "user", text: content, created_at: new Date().toISOString() };
    const submittedMessages = [...messages, userMessage];
    setMessages(submittedMessages);
    try {
      await waitForApiReady(() => setIsWakingApi(true));
      setIsWakingApi(false);
      const response = await fetch(`${API_URL}/api/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Chat-Session": chatSession,
        },
        body: JSON.stringify({ message: content }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(
          data.detail
          || `The assistant service returned an error (HTTP ${response.status}). Please try again shortly.`,
        );
      }
      if (!data.answer) throw new Error("The assistant returned an empty answer. Please try again.");
      const assistantMessage = {
        role: "assistant",
        text: data.answer,
        sources: data.sources || [],
        warnings: data.warnings || [],
        created_at: new Date().toISOString(),
      };
      setMessages((current) => [...current, assistantMessage]);
      setRecentChats((current) => updateRecentChatSessions(
        current,
        chatSession,
        [...submittedMessages, assistantMessage],
      ));
    } catch (requestError) {
      setError(requestError.message || "Couldn't connect to the assistant. Check your connection and try again.");
    } finally {
      setLoading(false);
      setLoadingStartedAt(null);
      setIsWakingApi(false);
      inputRef.current?.focus();
    }
  }

  function handleFeedScroll() {
    const feed = feedRef.current;
    if (feed) setShowScroll(feed.scrollHeight - feed.scrollTop - feed.clientHeight > 160);
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
        <a className="brand" href="#" onClick={(event) => event.preventDefault()} aria-label="Clarity home">
          <span className="brand-icon"><HeartPulse size={20} /></span>
          <span>clarity<span className="brand-period">.</span></span>
        </a>
        <button className="new-chat" onClick={startNewChat} disabled={loading}><Plus size={17} /> New conversation</button>
        <div className="sidebar-note">
          <div className="note-icon"><ShieldCheck size={17} /></div>
          <div><strong>Information, not diagnosis</strong><p>Get clear answers grounded in trusted medical sources. Don't share identifying details.</p></div>
        </div>
        <section className="sidebar-history" aria-label="Recent conversations">
          <div className="sidebar-history-heading"><MessageSquare size={13} /> RECENT CONVERSATIONS</div>
          {recentChats.length ? (
            <div className="sidebar-history-list">
              {recentChats.map((chat) => (
                <button
                  className={`sidebar-history-item ${chat.sessionId === chatSession ? "sidebar-history-item-active" : ""}`}
                  key={chat.sessionId}
                  onClick={() => openRecentChat(chat.sessionId)}
                  title={chat.title}
                  type="button"
                >
                  <MessageSquare size={13} />
                  <span>{chat.title}</span>
                </button>
              ))}
            </div>
          ) : (
            <p className="sidebar-history-empty">Recent conversations will appear here for 24 hours.</p>
          )}
        </section>
        <div className="sidebar-bottom">
          <span className="sidebar-label">YOUR HEALTH COMPANION</span>
          <div className="privacy-chip"><span className="privacy-dot" /> Chat history kept for 24 hours</div>
          <p className="sidebar-disclaimer">Messages are saved for up to 24 hours and sent to AI and search providers. Don't share identifying health details. For personal care, talk with a qualified health professional.</p>
        </div>
        <button className="sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="Close menu"><X size={19} /></button>
      </aside>
      {sidebarOpen && <button className="scrim" onClick={() => setSidebarOpen(false)} aria-label="Close navigation" />}

      <main className="main-panel">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setSidebarOpen(true)} aria-label="Open menu"><Menu size={19} /></button>
          <div className="topbar-context"><span className="context-dot" /> A calmer way to understand your health</div>
          <div className="topbar-actions">
            <div className="secure-label"><ShieldCheck size={15} /> 24-hour history</div>
          </div>
        </header>

        <section className="chat-area" aria-label="Health assistant conversation">
          <div className={`conversation ${messages.length ? "conversation-active" : ""}`} ref={feedRef} onScroll={handleFeedScroll}>
            {isWakingApi && !loading && (
              <div className="wake-notice" role="status">
                <span className="wake-spinner" aria-hidden="true" />
                <span>
                  <strong>Waking up the assistant</strong>
                  <small>The server may take a little time to start after inactivity. If you send a message now, it will wait until the server is ready.</small>
                </span>
              </div>
            )}
            {messages.length === 0 ? (
              <div className="welcome">
                <div className="welcome-orb"><div className="orb-ring" /><HeartPulse size={30} strokeWidth={1.6} /></div>
                <div className="eyebrow"><span /> YOUR PERSONAL HEALTH GUIDE</div>
                <h1>Health questions,<br /><em>meet clear answers.</em></h1>
                <p className="welcome-copy">A thoughtful starting point for understanding health topics, backed by trusted medical sources.</p>
                <div className="suggestion-label">TRY ASKING</div>
                <div className="suggestions">
                  {suggestions.map((suggestion, index) => (
                    <button className="suggestion-card" key={suggestion} onClick={() => sendMessage(suggestion)} disabled={loading}>
                      <span className={`suggestion-icon suggestion-${index}`}><Stethoscope size={16} /></span>
                      <span>{suggestion}</span><ArrowUp size={15} className="suggestion-arrow" />
                    </button>
                  ))}
                </div>
                <div className="trust-line"><Check size={14} /> Answers link to their sources</div>
              </div>
            ) : (
              <div className="message-list">
                {messages.map((message, index) => <Message key={`${index}-${message.role}`} message={message} />)}
                {loading && (
                  <div className="message-row assistant">
                    <div className="message-mark"><HeartPulse size={17} /></div>
                    <div className="typing-bubble" role="status" aria-live="polite">
                      <div className="typing-dots" aria-hidden="true"><span /><span /><span /></div>
                      <div className="typing-copy">
                        <strong>{isWakingApi ? "Waking up the assistant" : "Searching sources and preparing your answer"}</strong>
                        <small>
                          {isWakingApi
                            ? `The server may take a little while to start. Waiting ${formatElapsedTime(loadingElapsedSeconds)}…`
                            : `This can take a little while. Elapsed ${formatElapsedTime(loadingElapsedSeconds)}.`}
                        </small>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
          {showScroll && <button className="scroll-bottom" onClick={() => feedRef.current?.scrollTo({ top: feedRef.current.scrollHeight, behavior: "smooth" })} aria-label="Scroll to latest message"><ArrowDown size={16} /></button>}
        </section>

        <footer className="composer-wrap">
          <div className="composer-inner">
            <form className="composer" onSubmit={(event) => { event.preventDefault(); sendMessage(); }}>
              <input
                aria-label="Ask a health question"
                autoComplete="off"
                maxLength={2000}
                onChange={(event) => setInput(event.target.value)}
                placeholder="Ask a health question..."
                ref={inputRef}
                value={input}
              />
              <span className="input-count">{input.length > 1800 ? `${input.length}/2000` : ""}</span>
              <button className="send-button" aria-label="Send message" disabled={!input.trim() || loading} type="submit">
                <ArrowUp size={18} />
              </button>
            </form>
            <div className="footer-meta"><span><ShieldCheck size={13} /> History expires after 24 hours</span><span>Not a substitute for medical advice</span></div>
          </div>
        </footer>
      </main>
      {error && (
        <div className="error-modal-backdrop">
          <section
            className="error-modal"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="error-modal-title"
            aria-describedby="error-modal-message"
          >
            <div className="error-modal-icon"><AlertCircle size={21} /></div>
            <div className="error-modal-copy">
              <h2 id="error-modal-title">We couldn’t complete that request</h2>
              <p id="error-modal-message">{error}</p>
            </div>
            <button className="error-modal-close" onClick={() => setError("")} aria-label="Close error message">
              <X size={17} />
            </button>
            <button className="error-modal-action" onClick={() => setError("")} autoFocus>Got it</button>
          </section>
        </div>
      )}
    </div>
  );
}

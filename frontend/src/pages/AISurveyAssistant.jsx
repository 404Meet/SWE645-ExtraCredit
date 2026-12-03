import { useRef, useState } from "react";
import { queryAgent } from "../services/agentApi";

const prompts = [
  "Create a survey for Jane Smith. She liked dorms and sports.",
  "Show all surveys where students liked dorm rooms.",
  "Change Jane Smith's recommendation to Likely.",
  "Delete Jane Smith's survey."
];
const newSession = () => {
  // crypto.randomUUID requires HTTPS or localhost. getRandomValues also works on HTTP.
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
};

export default function AISurveyAssistant() {
  const [sessionId, setSessionId] = useState(newSession);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);
  async function send(text) {
    const message = text.trim();
    if (!message || sending.current) return;
    sending.current = true;
    setBusy(true); setError(""); setInput("");
    setMessages(old => [...old, {role:"user", text:message}]);
    try {
      const result = await queryAgent(sessionId, message);
      setMessages(old => [...old, {role:"assistant", text:result.response, trace:result.trace}]);
      setConfirm(result.requires_confirmation);
    } catch (err) {
      setError(err.message + " Check the survey list before retrying any write.");
    } finally { setBusy(false); sending.current = false; }
  }
  function reset() {
    setSessionId(newSession()); setMessages([]); setInput(""); setConfirm(false); setError("");
  }
  return <section className="form-card ai-page">
    <div className="ai-heading"><div><h1>AI Survey Assistant</h1><p>Manage student surveys using natural language.</p></div><button className="btn btn-secondary" disabled={busy} onClick={reset}>New chat</button></div>
    <div className="ai-layout">
      <aside className="ai-help"><h2>What you can do</h2><p>Create, search, update and delete surveys. Changes require your approval.</p>
        <h3>To create a survey</h3><p>Include full name, street address, city, state, ZIP, telephone, email, survey date, campus preferences, interest source and recommendation. Raffle and comments are optional.</p>
        <h3>Try a prompt</h3>{prompts.map(p => <button key={p} disabled={busy} className="ai-prompt" onClick={() => setInput(p)}>{p}</button>)}
      </aside>
      <div className="ai-chat">
        <div className="ai-messages" role="log" aria-live="polite">
          {!messages.length && <p className="ai-empty">Hi! Ask me to manage a survey or explore the survey records.</p>}
          {messages.map((m,i) => <article key={i} className={`ai-message ${m.role}`}><strong>{m.role === "user" ? "You" : "Survey Assistant"}</strong><div>{m.text}</div>{m.trace?.length > 0 && <details><summary>Workflow activity</summary>{m.trace.map((step,j) => <div key={j}>{step}</div>)}</details>}</article>)}
          {busy && <p role="status">Processing request…</p>}
          {error && <p role="alert" className="error">{error}</p>}
        </div>
        {confirm && <div className="ai-confirm"><span>Approve the pending action?</span><button className="btn" disabled={busy} onClick={() => send("Yes")}>Confirm</button><button className="btn btn-secondary" disabled={busy} onClick={() => send("No")}>Cancel</button></div>}
        <form className="ai-input" onSubmit={e => {e.preventDefault(); send(input);}}><textarea aria-label="Message" placeholder="Type your request…" value={input} onChange={e => setInput(e.target.value)} maxLength={5000} rows={2} disabled={busy}/><button className="btn" disabled={busy || !input.trim()}>Send</button></form>
      </div>
    </div>
  </section>;
}

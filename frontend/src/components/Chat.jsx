import { useEffect, useRef, useState } from "react";
import { askStream } from "../api.js";
import Answer from "./Answer.jsx";

const STARTERS = [
  "Give me an overview of how this project is structured",
  "How does authentication work?",
  "Where are API routes defined?",
  "How is data saved to the database?",
];

export default function Chat({ repo, onOpenSource }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const abortRef = useRef(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Update the last (assistant) message in place as events arrive.
  const updateLast = (fn) =>
    setMessages((prev) => [...prev.slice(0, -1), fn(prev[prev.length - 1])]);

  async function send(question) {
    if (!question.trim() || busy) return;
    const history = messages
      .filter((m) => m.content && !m.error)
      .map(({ role, content }) => ({ role, content }));

    setMessages((prev) => [
      ...prev,
      { role: "user", content: question },
      { role: "assistant", content: "", sources: [], pending: true },
    ]);
    setInput("");
    setBusy(true);
    abortRef.current = new AbortController();

    try {
      await askStream(
        repo.id,
        question,
        history,
        {
          onSources: ({ sources, retrieval_ms }) =>
            updateLast((m) => ({ ...m, sources, retrievalMs: retrieval_ms })),
          onToken: (t) => updateLast((m) => ({ ...m, content: m.content + t })),
          onDone: ({ total_ms }) => updateLast((m) => ({ ...m, totalMs: total_ms })),
          onError: (msg) => updateLast((m) => ({ ...m, error: msg })),
        },
        abortRef.current.signal
      );
    } catch (err) {
      if (err.name !== "AbortError") updateLast((m) => ({ ...m, error: err.message }));
    } finally {
      updateLast((m) => ({ ...m, pending: false }));
      setBusy(false);
    }
  }

  if (!repo) {
    return (
      <main className="chat empty-state">
        <h1>Ask questions about any codebase</h1>
        <p>Index a GitHub repository on the left, then ask how things work. Every answer cites the exact files and lines it came from.</p>
      </main>
    );
  }

  const ready = repo.status === "ready";

  return (
    <main className="chat">
      <header className="chat-header">
        <h2>{repo.name}</h2>
        <span className="muted">{repo.source}</span>
      </header>

      <div className="messages">
        {messages.length === 0 && ready && (
          <div className="starters">
            {STARTERS.map((s) => (
              <button key={s} onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {!ready && <p className="muted center">This repo isn't ready yet ({repo.status}).</p>}

        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="msg user">{m.content}</div>
          ) : (
            <div key={i} className="msg assistant">
              {m.pending && !m.content && !m.error && (
                <p className="muted">{m.sources?.length ? "Writing answer…" : "Searching the code…"}</p>
              )}
              <Answer text={m.content} sources={m.sources} onCite={onOpenSource} />
              {m.error && <p className="error">⚠ {m.error}</p>}
              {m.sources?.length > 0 && (
                <div className="source-chips">
                  {m.sources.map((s, j) => (
                    <button key={s.id} onClick={() => onOpenSource({ ...s, index: j + 1 })}>
                      [{j + 1}] {s.file_path}:{s.start_line}-{s.end_line}
                    </button>
                  ))}
                </div>
              )}
              {m.totalMs != null && (
                <div className="timing">retrieval {m.retrievalMs} ms · total {m.totalMs} ms</div>
              )}
            </div>
          )
        )}
        <div ref={bottomRef} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <textarea
          value={input}
          disabled={!ready}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(input);
            }
          }}
          placeholder="Ask about the code… (Enter to send, Shift+Enter for a new line)"
          rows={2}
        />
        {busy ? (
          <button type="button" onClick={() => abortRef.current?.abort()}>Stop</button>
        ) : (
          <button type="submit" disabled={!ready || !input.trim()}>Ask</button>
        )}
      </form>
    </main>
  );
}

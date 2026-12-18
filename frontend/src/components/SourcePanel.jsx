export default function SourcePanel({ source, onClose }) {
  const lines = source.content.split("\n");
  const s = source.scores || {};

  return (
    <aside className="source-panel">
      <header>
        <div>
          <div className="source-title">
            [{source.index}] {source.file_path}
          </div>
          <div className="muted">
            lines {source.start_line}–{source.end_line}
            {source.symbol && <> · <code>{source.symbol}</code></>} · {source.kind}
          </div>
        </div>
        <button onClick={onClose} aria-label="Close">✕</button>
      </header>

      {/* Showing every score makes the retrieval pipeline visible, which is great for demos. */}
      <div className="scores">
        <span>keyword rank: {s.keyword_rank ?? "–"}</span>
        <span>vector rank: {s.vector_rank ?? "–"}</span>
        {s.rerank_score != null && <span>rerank: {s.rerank_score}</span>}
      </div>

      <pre className="code">
        {lines.map((line, i) => (
          <div key={i} className="code-line">
            <span className="ln">{source.start_line + i}</span>
            <span>{line || " "}</span>
          </div>
        ))}
      </pre>
    </aside>
  );
}

import { useCallback, useEffect, useState } from "react";
import { addRepo, deleteRepo, listRepos, reindexRepo } from "../api.js";

const BUSY = new Set(["pending", "indexing"]);

export default function RepoSidebar({ selectedId, onSelect }) {
  const [repos, setRepos] = useState([]);
  const [source, setSource] = useState("");
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const list = await listRepos();
      setRepos(list);
      setError("");
      // Keep the selected repo's status fresh (e.g. indexing -> ready).
      const current = list.find((r) => r.id === selectedId);
      if (current) onSelect(current);
    } catch (e) {
      setError("Can't reach the backend. Is it running on port 8000?");
    }
  }, [selectedId, onSelect]);

  useEffect(() => {
    refresh();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Indexing runs in the background on the server; poll while any repo is busy.
  const anyBusy = repos.some((r) => BUSY.has(r.status));
  useEffect(() => {
    if (!anyBusy) return;
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [anyBusy, refresh]);

  async function handleAdd(e) {
    e.preventDefault();
    if (!source.trim()) return;
    try {
      const repo = await addRepo(source.trim());
      setSource("");
      onSelect(repo);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(repo) {
    if (!window.confirm(`Remove ${repo.name} and its index?`)) return;
    await deleteRepo(repo.id);
    if (repo.id === selectedId) onSelect(null);
    refresh();
  }

  async function handleReindex(repo) {
    await reindexRepo(repo.id).catch((err) => setError(err.message));
    refresh();
  }

  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="logo">◎</span> RepoLens
      </div>

      <form onSubmit={handleAdd} className="add-form">
        <input
          value={source}
          onChange={(e) => setSource(e.target.value)}
          placeholder="https://github.com/user/repo"
        />
        <button type="submit">Index</button>
      </form>
      {error && <p className="error">{error}</p>}

      <ul className="repo-list">
        {repos.map((r) => (
          <li
            key={r.id}
            className={r.id === selectedId ? "active" : ""}
            onClick={() => onSelect(r)}
          >
            <div className="repo-name">{r.name}</div>
            <div className={`status status-${r.status}`}>
              {BUSY.has(r.status) && <span className="spinner" />}
              {r.status === "ready" && `${r.file_count} files · ${r.chunk_count} chunks`}
              {r.status === "indexing" && "Indexing…"}
              {r.status === "pending" && "Queued…"}
              {r.status === "failed" && "Failed"}
            </div>
            {r.status === "failed" && r.error && <div className="repo-error">{r.error}</div>}
            <div className="repo-actions" onClick={(e) => e.stopPropagation()}>
              <button onClick={() => handleReindex(r)} disabled={BUSY.has(r.status)}>
                Re-index
              </button>
              <button onClick={() => handleDelete(r)}>Remove</button>
            </div>
          </li>
        ))}
        {repos.length === 0 && !error && (
          <li className="empty">Paste a public GitHub URL above to index your first repo.</li>
        )}
      </ul>
    </aside>
  );
}

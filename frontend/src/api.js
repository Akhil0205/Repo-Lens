// All calls to the backend live here, so components never build URLs themselves.
const BASE = import.meta.env.VITE_API_URL || "";

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.status === 204 ? null : res.json();
}

export const listRepos = () => request("/api/repos");
export const addRepo = (source) =>
  request("/api/repos", { method: "POST", body: JSON.stringify({ source }) });
export const deleteRepo = (id) => request(`/api/repos/${id}`, { method: "DELETE" });
export const reindexRepo = (id) => request(`/api/repos/${id}/reindex`, { method: "POST" });

/**
 * Ask a question and receive the answer as a stream of Server-Sent Events.
 *
 * We use fetch + a stream reader instead of the browser's EventSource,
 * because EventSource only supports GET requests and we need to POST a body.
 * SSE format: blocks separated by a blank line, each with "event:" and "data:" lines.
 */
export async function askStream(repoId, question, history, handlers, signal) {
  const res = await fetch(`${BASE}/api/repos/${repoId}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history }),
    signal,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // A network chunk can end in the middle of an event, so keep the
    // unfinished part in the buffer until the rest arrives.
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);

      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      const payload = data ? JSON.parse(data) : null;

      if (event === "sources") handlers.onSources?.(payload);
      else if (event === "token") handlers.onToken?.(payload);
      else if (event === "done") handlers.onDone?.(payload);
      else if (event === "error") handlers.onError?.(payload.message);
    }
  }
}

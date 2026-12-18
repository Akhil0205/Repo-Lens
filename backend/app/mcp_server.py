"""MCP server: lets AI assistants (Claude Desktop, Cursor, etc.) use RepoLens as a tool.

MCP (Model Context Protocol) is a standard way to give AI apps access to
tools and data. With this running, an assistant can call `search_code` on
any repo you've indexed, instead of you copy-pasting code into the chat.

Run:  python -m app.mcp_server      (from the backend/ folder)
"""

from mcp.server.mcpserver import MCPServer

from .db import get_conn
from .retrieval import search

mcp = MCPServer("repolens")


@mcp.tool()
def list_indexed_repos() -> str:
    """List the repositories RepoLens has indexed, with their ids."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, source, status, chunk_count FROM repos ORDER BY id"
        ).fetchall()
    if not rows:
        return "No repositories indexed yet."
    return "\n".join(f"id={r[0]} name={r[1]} status={r[3]} chunks={r[4]} source={r[2]}" for r in rows)


@mcp.tool()
def search_code(repo_id: int, query: str, top_k: int = 5) -> str:
    """Search an indexed repository with hybrid search + reranking.
    Returns the most relevant code chunks with file paths and line numbers."""
    results = search(repo_id, query, top_k=min(max(top_k, 1), 15))
    if not results:
        return "No matching code found."
    return "\n\n".join(
        f"### {r.file_path}:{r.start_line}-{r.end_line}" + (f" ({r.symbol})" if r.symbol else "")
        + f"\n```{r.language}\n{r.content}\n```"
        for r in results
    )


if __name__ == "__main__":
    mcp.run()

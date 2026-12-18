"""Prompt building and streaming answers from any OpenAI-compatible LLM.

Grounding: the model is told to answer ONLY from the retrieved code and to
cite it as [1], [2], ... matching the numbered sources. The frontend turns
those markers into clickable links, so every claim can be checked.
"""

from collections.abc import Iterator

from openai import OpenAI

from .config import get_settings
from .retrieval import Result

SYSTEM_PROMPT = """You are RepoLens, an assistant that answers questions about a software repository.

Rules:
1. Use ONLY the numbered code sources provided below. Do not invent files, functions or behaviour.
2. Cite sources inline with their number in square brackets, like [1] or [2][3], right after the claim they support.
3. If the sources don't contain the answer, say so plainly, mention what you did find, and suggest what the user could search for instead.
4. Prefer short explanations with small, relevant code excerpts over long ones.
5. Use Markdown. Put code in fenced blocks with the language name."""

MAX_HISTORY_MESSAGES = 6


def format_sources(results: list[Result]) -> str:
    blocks = []
    for i, r in enumerate(results, start=1):
        label = f"[{i}] {r.file_path}:{r.start_line}-{r.end_line}"
        if r.symbol:
            label += f" ({r.symbol})"
        blocks.append(f"{label}\n```{r.language}\n{r.content}\n```")
    return "\n\n".join(blocks)


def build_messages(question: str, results: list[Result], history: list[dict] | None = None) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in (history or [])[-MAX_HISTORY_MESSAGES:]:
        if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
            messages.append({"role": m["role"], "content": m["content"]})
    context = format_sources(results) if results else "(no relevant code was found)"
    messages.append({
        "role": "user",
        "content": f"Code sources:\n\n{context}\n\n---\nQuestion: {question}",
    })
    return messages


def _client() -> OpenAI:
    s = get_settings()
    if not s.llm_api_key or not s.llm_model:
        raise RuntimeError("Set LLM_API_KEY and LLM_MODEL in backend/.env")
    return OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key)


def stream_answer(question: str, results: list[Result], history: list[dict] | None = None) -> Iterator[str]:
    stream = _client().chat.completions.create(
        model=get_settings().llm_model,
        messages=build_messages(question, results, history),
        temperature=0.1,
        stream=True,
    )
    for event in stream:
        if event.choices and event.choices[0].delta.content:
            yield event.choices[0].delta.content

"""Code-aware chunking.

The quality of a RAG system is decided mostly here. If a chunk cuts a
function in half, neither half makes sense on its own and retrieval suffers.
So instead of splitting every N characters, we split along the structure of
the code:

* Python    -> parsed with the `ast` module; one chunk per function / class,
               large classes split into one chunk per method.
* JS/TS/Java/Go/Rust/C-like -> split at top-level declarations found with
               regular expressions (function, class, const x = ..., etc.).
* Markdown  -> split at headings.
* Anything else -> fixed windows of lines with overlap.

Any piece longer than MAX_LINES is further split into overlapping windows,
so no chunk is too big for the embedding model.
"""

import ast
import re
from dataclasses import dataclass

MAX_LINES = 80
OVERLAP = 10
MIN_SEGMENT_LINES = 3

LANGUAGES = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript",
    ".java": "java", ".kt": "kotlin", ".go": "go", ".rs": "rust",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp", ".cs": "csharp",
    ".php": "php", ".rb": "ruby", ".swift": "swift", ".scala": "scala",
    ".sql": "sql", ".sh": "shell",
    ".html": "html", ".css": "css", ".scss": "css", ".vue": "vue", ".svelte": "svelte",
    ".md": "markdown", ".mdx": "markdown", ".rst": "text", ".txt": "text",
    ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".json": "json",
}

BRACE_LANGUAGES = {
    "javascript", "typescript", "java", "kotlin", "go", "rust", "c", "cpp",
    "csharp", "php", "swift", "scala",
}

# A line at column 0 that starts a top-level declaration.
DECL_RE = re.compile(
    r"^(?:export\s+)?(?:default\s+)?(?:pub(?:\([^)]*\))?\s+)?(?:public\s+|private\s+|protected\s+|internal\s+)?"
    r"(?:static\s+|abstract\s+|final\s+|async\s+|unsafe\s+|inline\s+)*"
    r"(?:function\*?|class|interface|type|enum|struct|trait|impl|fn|func|def|const|let|var|object|record|module|namespace)\b"
)
# Pulls the name out of a declaration line.
NAME_RE = re.compile(
    r"\b(?:function\*?|class|interface|type|enum|struct|trait|impl|fn|func|def|const|let|var|object|record|module|namespace)"
    r"\s+(?:\([^)]*\)\s*)?([A-Za-z_$][\w$]*)"
)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)")


@dataclass
class Chunk:
    file_path: str
    language: str
    symbol: str | None
    kind: str
    start_line: int  # 1-based, inclusive
    end_line: int    # 1-based, inclusive
    content: str

    def embedding_text(self) -> str:
        """Text we embed. Adding the file path and symbol name gives the
        embedding model context that the raw code alone doesn't have."""
        header = f"File: {self.file_path}\nLanguage: {self.language}\n"
        if self.symbol:
            header += f"Symbol: {self.symbol}\n"
        return header + "\n" + self.content


def detect_language(file_path: str) -> str | None:
    dot = file_path.rfind(".")
    return LANGUAGES.get(file_path[dot:].lower()) if dot != -1 else None


def _windows(path, lang, lines, start, end, symbol, kind) -> list[Chunk]:
    """Make chunk(s) for lines[start..end] (1-based), splitting long ranges."""
    # Trim blank lines at both ends.
    while start <= end and not lines[start - 1].strip():
        start += 1
    while end >= start and not lines[end - 1].strip():
        end -= 1
    if start > end:
        return []
    out = []
    s = start
    while True:
        e = min(s + MAX_LINES - 1, end)
        out.append(Chunk(path, lang, symbol, kind, s, e, "\n".join(lines[s - 1:e])))
        if e >= end:
            break
        s = e - OVERLAP + 1
    return out


def _uncovered_runs(total: int, covered: set[int]) -> list[tuple[int, int]]:
    runs, start = [], None
    for ln in range(1, total + 1):
        if ln not in covered and start is None:
            start = ln
        elif ln in covered and start is not None:
            runs.append((start, ln - 1))
            start = None
    if start is not None:
        runs.append((start, total))
    return runs


def chunk_python(path: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return chunk_windows(path, "python", text)

    chunks: list[Chunk] = []
    covered: set[int] = set()
    defs = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

    for node in tree.body:
        if not isinstance(node, defs):
            continue
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        end = node.end_lineno or node.lineno
        covered.update(range(start, end + 1))

        if isinstance(node, ast.ClassDef) and end - start + 1 > MAX_LINES:
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            first_method = (
                min([methods[0].lineno] + [d.lineno for d in methods[0].decorator_list])
                if methods else end + 1
            )
            chunks += _windows(path, "python", lines, start, first_method - 1, node.name, "class")
            for m in methods:
                m_start = min([m.lineno] + [d.lineno for d in m.decorator_list])
                chunks += _windows(path, "python", lines, m_start, m.end_lineno or m.lineno,
                                   f"{node.name}.{m.name}", "method")
        else:
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            chunks += _windows(path, "python", lines, start, end, node.name, kind)

    # Imports, constants and top-level statements outside any def/class.
    for s, e in _uncovered_runs(len(lines), covered):
        chunks += _windows(path, "python", lines, s, e, None, "module")

    return sorted(chunks, key=lambda c: c.start_line)


def chunk_brace_language(path: str, lang: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    boundaries = [i + 1 for i, line in enumerate(lines) if DECL_RE.match(line)]

    # Attach comments / decorators directly above a declaration to it.
    adjusted = []
    for b in boundaries:
        s = b
        while s > 1 and lines[s - 2].strip().startswith(("//", "/*", "*", "@", "#[")):
            s -= 1
        adjusted.append(s)
    boundaries = sorted(set(adjusted))

    if not boundaries:
        return chunk_windows(path, lang, text)

    segments = []
    if boundaries[0] > 1:
        segments.append((1, boundaries[0] - 1, None, "module"))
    for i, b in enumerate(boundaries):
        end = boundaries[i + 1] - 1 if i + 1 < len(boundaries) else len(lines)
        decl_line = next((lines[j - 1] for j in range(b, end + 1) if DECL_RE.match(lines[j - 1])), lines[b - 1])
        m = NAME_RE.search(decl_line)
        segments.append((b, end, m.group(1) if m else None, "declaration"))

    # Merge tiny segments (e.g. a one-line `const X = 1`) into the previous one.
    merged: list[list] = []
    for s, e, sym, kind in segments:
        non_blank = sum(1 for ln in lines[s - 1:e] if ln.strip())
        if merged and non_blank < MIN_SEGMENT_LINES:
            merged[-1][1] = e
        else:
            merged.append([s, e, sym, kind])

    chunks = []
    for s, e, sym, kind in merged:
        chunks += _windows(path, lang, lines, s, e, sym, kind)
    return chunks


def chunk_markdown(path: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    heads = [(i + 1, m.group(2).strip()) for i, line in enumerate(lines) if (m := HEADING_RE.match(line))]
    if not heads:
        return chunk_windows(path, "markdown", text)
    chunks = []
    if heads[0][0] > 1:
        chunks += _windows(path, "markdown", lines, 1, heads[0][0] - 1, None, "section")
    for i, (ln, title) in enumerate(heads):
        end = heads[i + 1][0] - 1 if i + 1 < len(heads) else len(lines)
        chunks += _windows(path, "markdown", lines, ln, end, title, "section")
    return chunks


def chunk_windows(path: str, lang: str, text: str) -> list[Chunk]:
    lines = text.splitlines()
    return _windows(path, lang, lines, 1, len(lines), None, "window")


def chunk_file(path: str, text: str) -> list[Chunk]:
    lang = detect_language(path)
    if lang is None:
        return []
    if lang == "python":
        return chunk_python(path, text)
    if lang == "markdown":
        return chunk_markdown(path, text)
    if lang in BRACE_LANGUAGES:
        return chunk_brace_language(path, lang, text)
    return chunk_windows(path, lang, text)

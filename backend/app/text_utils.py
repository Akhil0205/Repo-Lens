"""Text helpers shared by indexing and querying.

Code is hard for normal keyword search: `getUserById`, `get_user_by_id` and
"get user by id" should all match each other. We fix that by splitting
identifiers into their parts and storing both the whole word and the parts.
"""

import re

IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|[A-Z]+|\d+")

# Words that appear in almost every question about code and carry no signal.
# (Postgres's ts_rank has no IDF, so we remove these ourselves.)
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "if", "in", "is", "it", "its", "me", "of", "on", "or",
    "show", "that", "the", "this", "to", "what", "when", "where", "which", "who",
    "why", "with", "you", "my", "we", "our", "there", "get", "gets", "set",
    "code", "file", "files", "function", "functions", "method", "class",
    "implemented", "implement", "implementation", "work", "works", "used", "use",
    "uses", "handle", "handled", "handles", "done", "happen", "happens", "find",
    "explain", "tell", "about", "repo", "repository", "project",
}


def split_identifier(word: str) -> list[str]:
    """`getUserById` -> ['get', 'user', 'by', 'id']; `MAX_RETRIES` -> ['max', 'retries']."""
    parts: list[str] = []
    for piece in word.split("_"):
        if piece:
            parts.extend(p.lower() for p in CAMEL_RE.findall(piece))
    return parts


def identifier_tokens(text: str) -> list[str]:
    """Every identifier, lowercased whole (underscores removed) plus its parts."""
    out: list[str] = []
    for word in IDENTIFIER_RE.findall(text):
        whole = word.replace("_", "").lower()
        if len(whole) >= 2:
            out.append(whole)
        out.extend(p for p in split_identifier(word) if len(p) >= 2)
    return out


def build_search_text(content: str, file_path: str, symbol: str | None) -> str:
    """What the keyword index sees: path + symbol + content + split identifiers."""
    path_words = " ".join(re.split(r"[^A-Za-z0-9]+", file_path))
    extra = " ".join(identifier_tokens(f"{symbol or ''} {file_path} {content}"))
    return f"{path_words} {symbol or ''}\n{content}\n{extra}"


def query_terms(query: str, max_terms: int = 24) -> list[str]:
    """Turn a natural-language question into safe, alphanumeric search terms."""
    seen: set[str] = set()
    terms: list[str] = []
    for tok in identifier_tokens(query):
        tok = re.sub(r"[^a-z0-9]", "", tok)
        if len(tok) < 2 or tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        terms.append(tok)
    return terms[:max_terms]

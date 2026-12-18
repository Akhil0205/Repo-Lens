from app.chunking import MAX_LINES, chunk_file

PY_SOURCE = '''import os

MAX_RETRIES = 3


@decorator
def load_config(path):
    """Load the config."""
    with open(path) as f:
        return f.read()


class Store:
    def get(self, key):
        return key
'''


def test_python_functions_and_classes_become_their_own_chunks():
    chunks = chunk_file("app/config.py", PY_SOURCE)
    by_symbol = {c.symbol: c for c in chunks}

    assert by_symbol["load_config"].kind == "function"
    # The decorator line belongs to the function chunk.
    assert by_symbol["load_config"].content.startswith("@decorator")
    assert by_symbol["Store"].kind == "class"
    # Imports and constants are kept in a module chunk.
    module = [c for c in chunks if c.kind == "module"]
    assert module and "MAX_RETRIES" in module[0].content


def test_large_python_class_is_split_by_method():
    methods = "\n".join(
        f"    def method_{i}(self):\n" + "\n".join(f"        x = {j}" for j in range(8)) + "\n"
        for i in range(15)
    )
    source = "class Big:\n    attr = 1\n\n" + methods
    chunks = chunk_file("big.py", source)
    symbols = [c.symbol for c in chunks]
    assert "Big" in symbols
    assert "Big.method_0" in symbols and "Big.method_14" in symbols
    assert all(c.end_line - c.start_line + 1 <= MAX_LINES for c in chunks)


def test_invalid_python_falls_back_to_windows():
    chunks = chunk_file("broken.py", "def oops(:\n    pass\n")
    assert chunks and chunks[0].kind == "window"


def test_javascript_splits_on_top_level_declarations():
    source = """import express from 'express';
import cors from 'cors';

// Creates the app
export function createApp() {
  const app = express();
  app.use(cors());
  return app;
}

export const getUserById = async (id) => {
  const user = await db.find(id);
  if (!user) throw new Error('not found');
  return user;
};

class UserService {
  constructor(db) {
    this.db = db;
  }
}
"""
    chunks = chunk_file("src/server.js", source)
    symbols = [c.symbol for c in chunks]
    assert "createApp" in symbols
    assert "getUserById" in symbols
    assert "UserService" in symbols
    create = next(c for c in chunks if c.symbol == "createApp")
    # The comment above the function is attached to it.
    assert create.content.startswith("// Creates the app")


def test_long_files_are_windowed_with_overlap_and_line_numbers_match():
    source = "\n".join(f"line {i}" for i in range(1, 201))
    chunks = chunk_file("notes.txt", source)
    assert len(chunks) >= 3
    for c in chunks:
        first = c.content.splitlines()[0]
        assert first == f"line {c.start_line}"
    # consecutive windows overlap
    assert chunks[1].start_line <= chunks[0].end_line


def test_markdown_splits_by_heading():
    source = "# Title\nintro\n\n## Setup\nrun it\n\n## Usage\nuse it\n"
    chunks = chunk_file("README.md", source)
    assert [c.symbol for c in chunks] == ["Title", "Setup", "Usage"]


def test_unknown_extensions_are_ignored():
    assert chunk_file("image.png", "binary") == []

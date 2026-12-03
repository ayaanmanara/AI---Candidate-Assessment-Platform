"""Safe repository text ingestion and chunking for retrieval-augmented generation.

This module deliberately performs no network or model calls. It only reads a
bounded set of text files from a cloned repository and preserves source
locations so later retrieval can cite the original implementation.
"""

from pathlib import Path
import re
from typing import Iterator

SUPPORTED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx",
    ".md", ".mdx", ".rst", ".txt",
    ".html", ".css", ".scss",
    ".json", ".yaml", ".yml", ".toml",
}
IGNORED_DIRECTORIES = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    "dist", "build", ".next", "coverage", ".pytest_cache",
}
IGNORED_FILENAMES = {
    ".env", ".env.local", ".env.development", ".env.production",
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
}
MAX_FILE_BYTES = 512_000
MAX_FILES = 500
MAX_CHUNKS = 2_000
MAX_CHUNK_CHARS = 4_000
OVERLAP_LINES = 8


def _is_eligible_file(path: Path, root: Path) -> bool:
    """Return True only for bounded, supported, non-secret text files."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False

    if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return False
    if path.name.lower() in IGNORED_FILENAMES:
        return False
    if path.name.lower().startswith(".env"):
        return False
    if any(part.lower() in IGNORED_DIRECTORIES for part in relative.parts):
        return False
    try:
        return path.stat().st_size <= MAX_FILE_BYTES
    except OSError:
        return False


def _split_text(text: str, max_chars: int = MAX_CHUNK_CHARS) -> Iterator[tuple[int, int, str]]:
    """Split text on blank-line boundaries, falling back to bounded line windows.

    Returned line numbers are 1-based and inclusive.
    """
    lines = text.splitlines()
    if not lines:
        return

    blocks: list[tuple[int, int, str]] = []
    start = 0
    for index, line in enumerate(lines):
        if not line.strip():
            if start < index:
                blocks.append((start, index - 1, "\n".join(lines[start:index])))
            start = index + 1
    if start < len(lines):
        blocks.append((start, len(lines) - 1, "\n".join(lines[start:])))

    current_lines: list[str] = []
    current_start = 0
    current_end = 0

    for block_start, block_end, block_text in blocks:
        if len(block_text) > max_chars:
            if current_lines:
                yield current_start + 1, current_end + 1, "\n".join(current_lines)
                current_lines = []
            cursor = block_start
            while cursor <= block_end:
                end = cursor
                size = 0
                while end <= block_end and (size + len(lines[end]) + 1 <= max_chars or end == cursor):
                    size += len(lines[end]) + 1
                    end += 1
                actual_end = end - 1
                yield cursor + 1, actual_end + 1, "\n".join(lines[cursor:end])
                if end > block_end:
                    break
                cursor = max(cursor + 1, end - OVERLAP_LINES)
            continue

        if current_lines and sum(len(item) + 1 for item in current_lines) + len(block_text) > max_chars:
            yield current_start + 1, current_end + 1, "\n".join(current_lines)
            current_lines = []

        if not current_lines:
            current_start = block_start
        current_lines.extend(block_text.splitlines())
        current_end = block_end

    if current_lines:
        yield current_start + 1, current_end + 1, "\n".join(current_lines)


def chunk_repository(repo_path: str) -> list[dict]:
    """Read supported repository files and return source-grounded chunks."""
    root = Path(repo_path).resolve()
    if not root.is_dir():
        raise ValueError("Repository path must point to an existing directory.")

    chunks: list[dict] = []
    files_seen = 0

    for path in sorted(root.rglob("*")):
        if len(chunks) >= MAX_CHUNKS or files_seen >= MAX_FILES:
            break
        if not _is_eligible_file(path, root):
            continue

        files_seen += 1
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue

        relative_path = path.relative_to(root).as_posix()
        language = path.suffix.lower().lstrip(".")
        for start_line, end_line, chunk_text in _split_text(content):
            if not chunk_text.strip():
                continue
            chunks.append({
                "source": relative_path,
                "start_line": start_line,
                "end_line": end_line,
                "language": language,
                "content": chunk_text,
            })
            if len(chunks) >= MAX_CHUNKS:
                break

    return chunks

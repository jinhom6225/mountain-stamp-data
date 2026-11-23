"""The data files (research.md §6-2 계약): envelope, previous copy and
atomic writes. Two files from one document (app plan A29):

- `data/mountains_v2.json` — the whole list, the 100 mountains then the
  plus set (app 1.1 reads it);
- `data/mountains.json` — the 100 mountains only, without the plus
  source (app 1.0 reads it, so it never sees the plus set).

Both are rewritten every successful run with the same `generatedAt`, so it
stays fresh for the app's 14-day stale rule; nothing is written when a run
is aborted. The previous copy is read from the v2 file (it has the plus
items a failed plus call keeps), else from the old single file."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

from .config import DATA_PATH, DATA_V2_PATH, PLUS, SCHEMA_VERSION, TOP100_SET, Source

Document = Dict[str, Any]


@dataclass(frozen=True)
class Previous:
    items: Dict[str, Document]
    sources: Dict[str, Document]
    warning: Optional[str]


def source_entry(source: Source, count: int, generated_at: str, extracted: Optional[str] = None) -> Document:
    """One `sources[]` entry; `extractedAt` is the list's own extraction time."""
    entry: Document = {"id": source.id, "name": source.name, "url": source.page, "count": count, "fetchedAt": generated_at}
    if extracted:
        entry["extractedAt"] = extracted
    return entry


def document(generated_at: str, sources: Sequence[Document], items: Sequence[Document]) -> Document:
    return {"schemaVersion": SCHEMA_VERSION, "generatedAt": generated_at, "sources": list(sources), "items": list(items)}


def _by_id(rows: Any, what: str) -> Dict[str, Document]:
    if not isinstance(rows, list):
        raise ValueError(what)
    result: Dict[str, Document] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError(what)
        result[row["id"]] = row
    return result


def top100_document(data: Mapping[str, Any]) -> Document:
    """[data] with the 100 mountains only (an item without `set` is one of
    them) and without the plus list's `sources[]` entry."""
    plus_ids = {item["id"] for item in data["items"] if item.get("set", TOP100_SET) != TOP100_SET}
    items = [item for item in data["items"] if item["id"] not in plus_ids]
    sources = [s for s in data["sources"] if s.get("id") != PLUS.id]
    return document(data["generatedAt"], sources, items)


def load_previous(repo: Path) -> Previous:
    path = repo / DATA_V2_PATH
    if not path.exists():
        path = repo / DATA_PATH
    if not path.exists():
        return Previous({}, {}, None)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("document")
        items = _by_id(data.get("items"), "items")
        sources = _by_id(data.get("sources", []), "sources")
    except (OSError, ValueError):
        return Previous({}, {}, f"data/{path.name} unreadable; treated as a first run")
    return Previous(items, sources, None)


def dumps(data: Mapping[str, Any]) -> str:
    """One field per line: weekly diffs stay readable on GitHub; gzip on
    the raw URL removes most of the extra size."""
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        os.replace(temp_name, path)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise


def write(repo: Path, data: Mapping[str, Any]) -> int:
    """Writes `data/mountains_v2.json` (all of [data]), then
    `data/mountains.json` (the 100 only); returns the v2 size in bytes."""
    text = dumps(data)
    write_text_atomic(repo / DATA_V2_PATH, text)
    write_text_atomic(repo / DATA_PATH, dumps(top100_document(data)))
    return len(text.encode("utf-8"))

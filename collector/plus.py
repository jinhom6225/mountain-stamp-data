"""100대명산플러스 (15125128): a second list of 100 other mountains, written
as the `plus` set (`p-<frtrlId>`) after the 100 mountains (app research D9,
D46).

Real-call facts (2026-11-24, fixture `ktc_plus_list.json`): the same nine
fields as 15125127, ids `9930000001`–`9930000100` (none shared with the 100
mountains), brackets are either a place ("가야산(서산)") or another name
("고리봉(두리봉)"). There is no POI list and no description source for these
mountains, so the text fields stay empty.

The plus list never stops a run: when the call fails, or the answer has too
many invalid rows or lost more than 20% of the previous plus mountains, the
previous plus items and their `sources[]` entry are kept as they were.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import guard
from .config import PLUS, SOURCES
from .errors import CallFailed, RunAborted
from .http_client import ApiClient
from .merge import build_item, labels, override_warnings as _override_warnings, region_of
from .output import Document, Previous, source_entry
from .overrides import Override
from .pages import fetch_all
from .records import ListMountain, RecordInvalid, parse_list_mountain

PLUS_SET = "plus"
PREFIX = "p-"
Log = Callable[[str], None]


@dataclass(frozen=True)
class PlusFetch:
    rows: Tuple[ListMountain, ...]
    raw_count: int
    invalid: int


@dataclass(frozen=True)
class PlusOutcome:
    items: Tuple[Document, ...]
    source: Optional[Document]
    warnings: Tuple[str, ...]
    failed: bool


def plus_id(mountain: ListMountain) -> str:
    return f"{PREFIX}{mountain.frtrl_id}"


def enabled() -> bool:
    return bool(SOURCES.get(PLUS.id))


def fetch(client: ApiClient, log: Log) -> Optional[PlusFetch]:
    """This run's plus rows, or None when the source is off or the call failed."""
    if not enabled():
        return None
    try:
        raw = fetch_all(client, PLUS)
    except CallFailed as error:
        log(f"warning: {PLUS.id} failed ({error.describe()}); previous plus list kept")
        return None
    unique: Dict[str, ListMountain] = {}
    invalid = 0
    for position, row in enumerate(raw, start=1):
        try:
            mountain = parse_list_mountain(row)
        except RecordInvalid as error:
            invalid += 1
            log(f"warning: {PLUS.id} row #{position}: {error}")
            continue
        if mountain.frtrl_id in unique:
            invalid += 1
            continue
        unique[mountain.frtrl_id] = mountain
    log(f"fetched: {PLUS.id} rows={len(raw)} invalid={invalid}")
    return PlusFetch(tuple(unique.values()), len(raw), invalid)


def plus_labels(rows: Sequence[ListMountain], top_names: Sequence[str]) -> Dict[str, str]:
    """The source bracket ("가야산 (서산)"); a plain name that one of the 100
    mountains also has gets its first 시군 ("금오산 (예산)")."""
    first = labels(rows)
    taken = set(top_names)
    result: Dict[str, str] = {}
    for m in rows:
        label = first[f"m-{m.frtrl_id}"]
        region = region_of(m.address)
        if not m.qualifier and m.name in taken and region:
            label = f"{m.name} ({region})"
        result[plus_id(m)] = label
    return result


def build_items(rows: Sequence[ListMountain], top_names: Sequence[str], overrides: Mapping[str, Override]) -> List[Document]:
    ordered = sorted(rows, key=lambda m: (m.name, m.qualifier or "", m.frtrl_id))
    names = plus_labels(ordered, top_names)
    return [
        build_item(m, names[plus_id(m)], overrides.get(plus_id(m)), None, None, None, item_id=plus_id(m), set_name=PLUS_SET)
        for m in ordered
    ]


def override_warnings(rows: Sequence[ListMountain], overrides: Mapping[str, Override]) -> List[str]:
    return _override_warnings(rows, overrides, prefix=PREFIX)


def _kept(previous: Previous, warnings: Sequence[str]) -> PlusOutcome:
    items = tuple(item for item in previous.items.values() if item.get("set") == PLUS_SET)
    return PlusOutcome(items, previous.sources.get(PLUS.id), tuple(warnings), True)


def _guard(fetched: PlusFetch, previous_count: int) -> Optional[str]:
    try:
        guard.check_invalid(fetched.raw_count, fetched.invalid)
        guard.check_drop(previous_count, len(fetched.rows))
    except RunAborted as error:
        return f"{PLUS.id}: {error}; previous plus list kept"
    return None


def resolve(
    fetched: Optional[PlusFetch],
    previous: Previous,
    top_names: Sequence[str],
    overrides: Mapping[str, Override],
    generated_at: str,
) -> PlusOutcome:
    """The plus items and `sources[]` entry this run writes."""
    if not enabled():
        return PlusOutcome((), None, (), False)
    if fetched is None:
        return _kept(previous, ())
    previous_count = sum(1 for item in previous.items.values() if item.get("set") == PLUS_SET)
    problem = _guard(fetched, previous_count)
    if problem:
        return _kept(previous, (problem,))
    extracted = Counter(m.extracted for m in fetched.rows).most_common(1)
    source = source_entry(PLUS, len(fetched.rows), generated_at, extracted[0][0] if extracted else None)
    items = build_items(fetched.rows, top_names, overrides)
    return PlusOutcome(tuple(items), source, tuple(override_warnings(fetched.rows, overrides)), False)

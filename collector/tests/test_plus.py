"""100대명산플러스 (15125128, app research D46): a separate `plus` set next to
the 100 mountains. The plus list never changes the top-100 items and a
failed or shrunken plus answer never stops the top-100 refresh."""

import json
import unittest
from pathlib import Path

from collector import plus
from collector.http_client import RawResponse
from collector.overrides import load_overrides
from collector.records import parse_list_mountain
from collector.tests.support import (
    FIRST_RUN_UTC,
    REAL_OVERRIDES,
    SECOND_RUN_AT,
    FakeDataGoKr,
    real_bytes,
    real_list,
    real_plus,
    run_collect,
    temp_repo,
)

TIMEOUT_504 = RawResponse(504, real_bytes("ktc_plus_list_504.json"))
PLUS_PAGE = "https://www.data.go.kr/data/15125128/openapi.do"


def read(repo: Path) -> dict:
    """The whole list (`mountains_v2.json`, app 1.1 — plan A29)."""
    return json.loads((repo / "data" / "mountains_v2.json").read_text(encoding="utf-8"))


def read_v1(repo: Path) -> dict:
    """The 100 mountains only (`mountains.json`, app 1.0 — plan A29)."""
    return json.loads((repo / "data" / "mountains.json").read_text(encoding="utf-8"))


def of_set(data: dict, name: str) -> list:
    return [i for i in data["items"] if i["set"] == name]


def by_id(data: dict) -> dict:
    return {i["id"]: i for i in data["items"]}


PLUS_ROWS = [parse_list_mountain(row) for row in real_plus()]
TOP_ROWS = [parse_list_mountain(row) for row in real_list()]


class RealPlusListTest(unittest.TestCase):
    def test_hundred_rows_with_their_own_ids(self):
        ids = {m.frtrl_id for m in PLUS_ROWS}
        self.assertEqual(len(PLUS_ROWS), 100)
        self.assertEqual(len(ids), 100)
        self.assertEqual(min(ids), "9930000001")
        self.assertEqual(max(ids), "9930000100")
        self.assertFalse(ids & {m.frtrl_id for m in TOP_ROWS})


class PlusItemsTest(unittest.TestCase):
    def setUp(self):
        self.items = plus.build_items(PLUS_ROWS, {m.name for m in TOP_ROWS}, load_overrides(REAL_OVERRIDES))
        self.by_id = {i["id"]: i for i in self.items}

    def test_ids_set_and_no_description(self):
        gasan = self.by_id["p-9930000001"]
        self.assertEqual((gasan["set"], gasan["name"], gasan["label"], gasan["sido"]), ("plus", "가산", "가산", "경북"))
        self.assertEqual(gasan["heightM"], 901.8)
        self.assertEqual(gasan["stamp"], [{"lat": 36.03752, "lng": 128.58306, "name": "정상"}])
        self.assertEqual(gasan["stampSource"], "list")
        for field in ("subtitle", "reason", "summary", "details", "transport", "tourism", "courses"):
            self.assertEqual(gasan[field], "", field)
        self.assertIsNone(gasan["updated"])

    def test_labels(self):
        labels = {i["id"]: i["label"] for i in self.items}
        self.assertEqual(labels["p-9930000002"], "가야산 (서산)")
        self.assertEqual(labels["p-9930000012"], "고리봉 (두리봉)")
        # Same name as one of the 100 mountains: the first 시군 of the address.
        self.assertEqual(labels["p-9930000017"], "금오산 (예산)")
        self.assertEqual(labels["p-9930000098"], "화악산 (청도)")
        self.assertEqual(labels["p-9930000082"], "응봉산 (삼척)")
        self.assertEqual(len(set(labels.values())), 100)

    def test_sorted_by_name(self):
        self.assertEqual([i["label"] for i in self.items[:3]], ["가산", "가야산 (광양)", "가야산 (서산)"])

    def test_overrides_move_two_wrong_points(self):
        self.assertEqual(self.by_id["p-9930000027"]["stampSource"], "override")  # 대덕산
        self.assertEqual(self.by_id["p-9930000050"]["stampSource"], "override")  # 복주산
        self.assertEqual(sum(1 for i in self.items if i["stampSource"] == "override"), 2)

    def test_override_warnings_only_for_plus_ids(self):
        warnings = plus.override_warnings(PLUS_ROWS, load_overrides(REAL_OVERRIDES))
        self.assertEqual(warnings, [])


class PlusRunTest(unittest.TestCase):
    def test_first_run_writes_both_sets(self):
        with temp_repo() as repo:
            result = run_collect(repo)
            data = read(repo)
        self.assertEqual(result.code, 0, result.text)
        self.assertEqual(result.transport.kinds(), ["list", "poi", "trail", "info", "plus"])
        self.assertEqual([i["set"] for i in data["items"]], ["top100"] * 100 + ["plus"] * 100)
        source = data["sources"][-1]
        self.assertEqual((source["id"], source["url"], source["count"]), ("ktcPlus", PLUS_PAGE, 100))
        self.assertEqual((source["fetchedAt"], source["extractedAt"]), (FIRST_RUN_UTC, "2026-11-23 05:52:19"))
        self.assertIn("산 100 · 플러스 100 · 검증 탈락 0", result.notice)

    def test_the_v1_file_keeps_only_the_100(self):
        # App 1.0 reads mountains.json: no plus item and no plus source.
        with temp_repo() as repo:
            run_collect(repo)
            whole = read(repo)
            v1 = read_v1(repo)
        self.assertEqual(v1["items"], of_set(whole, "top100"))
        self.assertEqual(len(v1["items"]), 100)
        self.assertEqual([s["id"] for s in v1["sources"]], ["ktc", "ktcPoi", "kfsTrail", "kfsMnt"])
        self.assertEqual(v1["generatedAt"], whole["generatedAt"])

    def test_failed_plus_still_writes_both_files(self):
        with temp_repo() as repo:
            run_collect(repo)
            before = read_v1(repo)
            result = run_collect(repo, FakeDataGoKr(errors={"plus": TIMEOUT_504}), now=SECOND_RUN_AT)
            after_v1 = read_v1(repo)
            after = read(repo)
        self.assertEqual(result.code, 0, result.text)
        self.assertEqual(after_v1["items"], before["items"])
        self.assertEqual(len(of_set(after, "plus")), 100)

    def test_top100_items_are_the_same_with_or_without_plus(self):
        with temp_repo() as repo:
            run_collect(repo)
            with_plus = of_set(read(repo), "top100")
        with temp_repo() as repo:
            result = run_collect(repo, FakeDataGoKr(errors={"plus": TIMEOUT_504}))
            without = read(repo)
        self.assertEqual(result.code, 0, result.text)
        self.assertEqual(json.dumps(with_plus, ensure_ascii=False), json.dumps(without["items"], ensure_ascii=False))
        self.assertNotIn("ktcPlus", [s["id"] for s in without["sources"]])

    def test_failed_plus_keeps_previous_plus_items(self):
        with temp_repo() as repo:
            run_collect(repo)
            before = read(repo)
            result = run_collect(repo, FakeDataGoKr(errors={"plus": TIMEOUT_504}), now=SECOND_RUN_AT)
            after = read(repo)
        self.assertEqual(result.code, 0, result.text)
        self.assertEqual(of_set(after, "plus"), of_set(before, "plus"))
        self.assertEqual(after["generatedAt"], "2026-11-16T19:10:00Z")
        source = next(s for s in after["sources"] if s["id"] == "ktcPlus")
        self.assertEqual(source["fetchedAt"], FIRST_RUN_UTC)
        self.assertIn("실패한 원천 (이전 글 유지): ktcPlus", result.notice)
        self.assertTrue(result.commit_message.startswith("chore(data): refresh mountain list (no mountain changes)"))
        self.assertEqual(result.transport.kinds().count("plus"), 6)  # first try + 5 retries

    def test_shrunken_plus_list_keeps_previous_plus_items(self):
        with temp_repo() as repo:
            run_collect(repo)
            before = read(repo)
            result = run_collect(repo, FakeDataGoKr(rows={**FakeDataGoKr().rows, "plus": real_plus()[:79]}))
            after = read(repo)
        self.assertEqual(result.code, 0, result.text)
        self.assertEqual(of_set(after, "plus"), of_set(before, "plus"))
        self.assertIn("warning: ktcPlus", result.out)

    def test_top100_drop_rule_ignores_plus(self):
        with temp_repo() as repo:
            run_collect(repo)
            dropped = run_collect(repo, FakeDataGoKr(rows={**FakeDataGoKr().rows, "list": real_list()[:79]}))
            self.assertEqual(dropped.code, 1)
            kept = run_collect(repo, FakeDataGoKr(rows={**FakeDataGoKr().rows, "list": real_list()[:80]}))
        self.assertEqual(kept.code, 0, kept.text)

    def test_plus_change_is_reported(self):
        rows = real_plus()
        rows[0] = {**rows[0], "aslAltide": 902.0}
        with temp_repo() as repo:
            run_collect(repo)
            result = run_collect(repo, FakeDataGoKr(rows={**FakeDataGoKr().rows, "plus": rows}))
            data = read(repo)
        self.assertIn("(+0 new, ~0 moved, ~1 height, ~0 info, -0 removed)", result.commit_message)
        self.assertEqual(by_id(data)["p-9930000001"]["heightM"], 902.0)


if __name__ == "__main__":
    unittest.main()

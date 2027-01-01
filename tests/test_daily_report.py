"""Tests for storyvideo.daily_report."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storyvideo import daily_report


def _sample_history() -> list[dict]:
    entries = []
    for day in range(18, 25):
        entries.append({
            "date": f"2026-12-{day:02d}",
            "title": f"Sample Video {day} #shorts",
            "series": "Space",
            "duration": 38.0,
            "video_id": f"vid{day:02d}",
            "privacy": "public",
            "fb_id": f"fb{day}",
            "ig_id": f"ig{day}",
            "views": 120,
            "likes": 5,
            "engaged_views": 60,
            "avg_view_pct": 70.0,
            "subs_gained": 1,
        })
    entries.append({
        "date": "2026-12-25",
        "title": "Today Short #shorts",
        "series": "Animals",
        "duration": 35.0,
        "video_id": "vid25",
        "privacy": "public",
        "fb_id": "fb25",
        "ig_id": "ig25",
        "views": 80,
        "likes": 3,
        "engaged_views": 45,
        "avg_view_pct": 82.0,
        "subs_gained": 0,
    })
    return entries


class TestDailyReport(unittest.TestCase):
    def test_healthy_day_returns_ok(self) -> None:
        severity, md = daily_report.build_report(
            _sample_history(),
            {},
            "2026-12-25",
            meta_health={"configured": True, "status": "ok", "days_left": 30.0},
        )
        self.assertEqual(severity, "ok")
        self.assertIn("🟢 正常", md)
        self.assertIn("Today Short #shorts", md)
        self.assertIn("剩 30.0 天", md)

    def test_missing_today_short_returns_error(self) -> None:
        severity, md = daily_report.build_report(
            _sample_history(),
            {"2026-12-26": 2},
            "2026-12-26",
        )
        self.assertEqual(severity, "error")
        self.assertIn("🔴 異常", md)
        self.assertIn("尚未在 `channel/history.json` 看到已發布的 Short", md)
        self.assertIn("今日重試 2 次", md)

    def test_meta_expiring_and_workflow_failure_trigger_error(self) -> None:
        runs = [
            {
                "databaseId": 999,
                "workflowName": "Daily Short",
                "conclusion": "failure",
                "createdAt": "2026-12-25T01:00:00Z",
            },
            {
                "databaseId": 998,
                "workflowName": "Daily Review",
                "conclusion": "failure",
                "createdAt": "2026-12-25T01:30:00Z",
            },
        ]
        severity, md = daily_report.build_report(
            _sample_history(),
            {},
            "2026-12-25",
            runs=runs,
            meta_health={"configured": True, "status": "warn", "days_left": 9.5},
        )
        self.assertEqual(severity, "error")
        self.assertIn("Meta 資料存取授權剩餘 9.5 天", md)
        self.assertIn("近 48 小時有 1 筆 GitHub Actions 失敗", md)
        self.assertIn("actions/runs/999", md)
        self.assertNotIn("actions/runs/998", md)

    def test_low_views_streak_triggers_warn(self) -> None:
        hist = _sample_history()
        for e in hist[-6:]:
            e["views"] = 1
        severity, md = daily_report.build_report(hist, {}, "2026-12-25")
        self.assertEqual(severity, "warn")
        self.assertIn("🟡 需注意", md)
        self.assertIn("Shorts 幾乎未進入推薦推播池", md)

    def test_cli_writes_report_and_severity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            hist_f = p / "history.json"
            att_f = p / "attempts.json"
            out_f = p / "report.md"
            sev_f = p / "sev.txt"
            hist_f.write_text(json.dumps(_sample_history()), encoding="utf-8")
            att_f.write_text("{}", encoding="utf-8")

            rc = daily_report.main([
                "--date", "2026-12-25",
                "--history", str(hist_f),
                "--attempts", str(att_f),
                "--out", str(out_f),
                "--severity-out", str(sev_f),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(sev_f.read_text(encoding="utf-8"), "ok")
            self.assertIn("2026-12-25 AI Story 每日巡檢與檢討", out_f.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

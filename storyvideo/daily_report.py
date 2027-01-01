"""Daily cloud monitoring & review report for AI Story (Cloud finds the world).

Generates a concise Traditional Chinese Markdown report covering:
- Today's Short publishing status (YouTube public + FB Reel + IG Reel)
- Recent gap days & retry attempts (channel/attempts.json)
- Recent GitHub Actions failures & open issues
- Meta 90-day data-access token health (when META_PAGE_TOKEN is configured)
- Recent Shorts views/retention trend & automated review takeaways

Usage:
  python -m storyvideo.daily_report [--date YYYY-MM-DD] [--runs-json FILE]
      [--issues-json FILE] [--check-meta] [--out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TAIPEI = timezone(timedelta(hours=8))
HISTORY_PATH = Path("channel/history.json")
ATTEMPTS_PATH = Path("channel/attempts.json")
CHANNEL_YAML_PATH = Path("channel/channel.yaml")
META_WARN_DAYS = 14


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _load_channel_paused(path: Path = CHANNEL_YAML_PATH) -> bool:
    if not path.exists():
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.split("#", 1)[0].strip()
        if stripped.startswith("paused:"):
            val = stripped.split(":", 1)[1].strip().lower()
            return val in ("true", "yes", "1")
    return False


def check_meta_health(warn_days: int = META_WARN_DAYS) -> dict[str, Any]:
    """Check Meta Page token validity and data-access expiration days left."""
    if not all(os.environ.get(k) for k in ("META_PAGE_ID", "META_PAGE_TOKEN", "IG_USER_ID")):
        return {"configured": False}
    try:
        from . import meta

        d = meta.api("GET", "debug_token", input_token=os.environ["META_PAGE_TOKEN"]).get("data", {})
        is_valid = bool(d.get("is_valid"))
        exp = d.get("data_access_expires_at") or 0
        days_left = (exp - time.time()) / 86400 if exp else None
        status = "ok"
        if not is_valid:
            status = "error"
        elif days_left is not None and days_left < warn_days:
            status = "warn"
        return {
            "configured": True,
            "status": status,
            "is_valid": is_valid,
            "days_left": round(days_left, 1) if days_left is not None else None,
        }
    except Exception as e:
        return {"configured": True, "status": "error", "error": str(e)[:200]}


def _summarize_window(entries: list[dict[str, Any]]) -> dict[str, Any]:
    views = [e["views"] for e in entries if isinstance(e.get("views"), (int, float))]
    subs = sum((e.get("subs_gained") or 0) for e in entries if isinstance(e.get("subs_gained"), (int, float)))
    pcts = [
        e["avg_view_pct"]
        for e in entries
        if isinstance(e.get("avg_view_pct"), (int, float)) and 0 < e["avg_view_pct"] < 200
    ]
    engs = [
        (e["engaged_views"] / e["views"]) * 100
        for e in entries
        if isinstance(e.get("views"), (int, float))
        and e["views"] > 0
        and isinstance(e.get("engaged_views"), (int, float))
    ]
    vs_sorted = sorted(views)
    median = vs_sorted[len(vs_sorted) // 2] if vs_sorted else None
    return {
        "count": len(entries),
        "rated_count": len(views),
        "avg_views": round(sum(views) / len(views), 1) if views else None,
        "median_views": median,
        "max_views": max(views) if views else None,
        "low_views_count": sum(1 for v in views if v < 5),
        "subs": int(subs),
        "avg_view_pct": round(sum(pcts) / len(pcts), 1) if pcts else None,
        "engaged_pct": round(sum(engs) / len(engs), 1) if engs else None,
    }


def _recent_gap_days(history: list[dict[str, Any]], today: date, lookback: int = 7) -> list[str]:
    published = {str(e.get("date", "")) for e in history}
    gaps = []
    for offset in range(1, lookback + 1):
        d = (today - timedelta(days=offset)).isoformat()
        if d not in published:
            gaps.append(d)
    return list(reversed(gaps))


def _filter_recent_failures(runs: list[dict[str, Any]], today: date, hours: int = 48) -> list[dict[str, Any]]:
    cutoff = datetime(today.year, today.month, today.day, 23, 59, 59, tzinfo=TAIPEI) - timedelta(hours=hours)
    failures = []
    for r in runs:
        if r.get("workflowName") == "Daily Review":
            continue
        if r.get("conclusion") not in ("failure", "timed_out"):
            continue
        created_raw = r.get("createdAt") or ""
        try:
            created = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
        except ValueError:
            failures.append(r)
            continue
        if created >= cutoff:
            failures.append(r)
    return failures


def build_report(
    history: list[dict[str, Any]],
    attempts: dict[str, int],
    today_str: str,
    *,
    paused: bool = False,
    runs: list[dict[str, Any]] | None = None,
    open_issues: list[dict[str, Any]] | None = None,
    meta_health: dict[str, Any] | None = None,
    repo: str = "NTCloudy/ai-story-video",
) -> tuple[str, str]:
    """Return (severity, markdown_report) where severity is 'ok', 'warn', or 'error'."""
    today = date.fromisoformat(today_str)
    runs = runs or []
    open_issues = [i for i in (open_issues or []) if "daily-review" not in [lbl.get("name") for lbl in i.get("labels", [])]]
    meta_health = meta_health or {"configured": False}

    today_entries = [e for e in history if e.get("date") == today_str]
    recent_gaps = _recent_gap_days(history, today, lookback=7)
    recent_failures = _filter_recent_failures(runs, today, hours=48)
    today_attempts = int(attempts.get(today_str, 0))

    # Performance windows: recent 7 rated entries vs previous 14 rated entries
    rated = [e for e in history if isinstance(e.get("views"), (int, float))]
    recent_7 = _summarize_window(rated[-7:])
    prev_14 = _summarize_window(rated[-21:-7])

    alerts: list[str] = []
    warnings: list[str] = []

    if not paused:
        if len(today_entries) == 0:
            alerts.append(f"今日（{today_str}）尚未在 `channel/history.json` 看到已發布的 Short。")
        elif len(today_entries) > 1:
            warnings.append(f"今日（{today_str}）出現 {len(today_entries)} 筆發布紀錄，請確認是否重複發片。")
        else:
            e = today_entries[0]
            if e.get("privacy") != "public":
                alerts.append(f"今日影片 YouTube 狀態為 `{e.get('privacy')}`（非 public）。")
            if not e.get("fb_id"):
                warnings.append("今日影片尚未同步到 Facebook Reels（待下次自動補發或跑 `FB / IG → catchup`）。")
            if not e.get("ig_id"):
                warnings.append("今日影片尚未同步到 Instagram Reels（待下次自動補發或跑 `FB / IG → catchup`）。")

    if recent_failures:
        alerts.append(f"近 48 小時有 {len(recent_failures)} 筆 GitHub Actions 失敗。")

    if meta_health.get("configured"):
        if meta_health.get("status") == "error":
            detail = meta_health.get("error") or "權杖無效"
            alerts.append(f"Meta（FB / IG）授權異常：{detail}。")
        elif meta_health.get("status") == "warn":
            alerts.append(f"Meta 資料存取授權剩餘 {meta_health.get('days_left')} 天（< {META_WARN_DAYS} 天），請盡快續期。")

    if recent_gaps:
        warnings.append(f"近 7 天有 {len(recent_gaps)} 天未發片：{', '.join(recent_gaps)}。")

    if recent_7["rated_count"] >= 5 and recent_7["low_views_count"] >= recent_7["rated_count"] - 1:
        warnings.append(
            f"近 {recent_7['rated_count']} 支已統計影片中有 {recent_7['low_views_count']} 支觀看 < 5（平均 {recent_7['avg_views']}），"
            "顯示 Shorts 幾乎未進入推薦推播池。"
        )

    if open_issues:
        warnings.append(f"目前有 {len(open_issues)} 個未關閉 Issue 待確認。")

    severity = "error" if alerts else ("warn" if warnings else "ok")
    badge = {"ok": "🟢 正常", "warn": "🟡 需注意", "error": "🔴 異常"}[severity]

    lines: list[str] = [
        f"## {today_str} AI Story 每日巡檢與檢討｜{badge}",
        "",
    ]

    # One-line summary
    if alerts:
        lines.append(f"**重點摘要**：{' '.join(alerts)}")
    elif warnings:
        lines.append(f"**重點摘要**：今日發片流程正常，但有 {len(warnings)} 項待留意（詳見檢討）。")
    else:
        lines.append("**重點摘要**：今日發片、三平台同步與排程皆正常，無異常項目。")
    lines.append("")

    # Today's video
    lines.append("### 1. 今日影片")
    if paused:
        lines.append("- 頻道目前為 `paused: true`（已暫停自動發片）。")
    elif not today_entries:
        lines.append(f"- 今日尚無發布紀錄（今日已重試次數：`{today_attempts}`）。")
    else:
        for e in today_entries:
            vid = e.get("video_id") or ""
            yt_url = f"https://www.youtube.com/shorts/{vid}" if vid else "無"
            fb_url = e.get("fb_url") or (f"https://www.facebook.com/reel/{e['fb_id']}/" if e.get("fb_id") else "未同步")
            ig_url = e.get("ig_url") or (f"ig_id={e['ig_id']}" if e.get("ig_id") else "未同步")
            lines.append(f"- **{e.get('title', '(無標題)')}**（{e.get('series', '-')}｜{e.get('duration', '-')}s）")
            lines.append(f"  - YouTube：{yt_url}（`{e.get('privacy', '?')}`）")
            lines.append(f"  - FB：{fb_url}｜IG：{ig_url}")
    lines.append("")

    # Health table
    meta_cell = "未設定 secrets（略過）"
    if meta_health.get("configured"):
        if meta_health.get("status") == "error":
            meta_cell = f"❌ 異常（{meta_health.get('error') or '權杖失效'}）"
        else:
            dleft = meta_health.get("days_left")
            meta_cell = f"{'⚠️' if meta_health.get('status') == 'warn' else '✅'} 剩 {dleft} 天" if dleft is not None else "✅ 有效"

    lines.extend([
        "### 2. 系統巡檢總表",
        "| 項目 | 狀態 |",
        "|---|---|",
        f"| 累計 Shorts | {len(history)} 支 |",
        f"| 今日發布 | {len(today_entries)} 筆（今日重試 {today_attempts} 次） |",
        f"| 近 7 天斷更 | {'無' if not recent_gaps else ', '.join(recent_gaps)} |",
        f"| 近 48h Actions 失敗 | {len(recent_failures)} 筆 |",
        f"| Meta 授權 | {meta_cell} |",
        f"| Open Issues | {len(open_issues)} 筆 |",
        "",
    ])

    if recent_failures:
        lines.append("#### 失敗的 Workflow Runs")
        for r in recent_failures[:8]:
            rid = r.get("databaseId", "")
            url = f"https://github.com/{repo}/actions/runs/{rid}" if rid else ""
            lines.append(f"- `{r.get('workflowName', '?')}` ({r.get('createdAt', '')[:16]}Z) — {r.get('conclusion')} {url}")
        lines.append("")

    # Performance review
    def _fmt(val: Any, suffix: str = "") -> str:
        return "-" if val is None else f"{val}{suffix}"

    lines.extend([
        "### 3. 流量與成效檢討",
        "| 區間 | 樣本數 | 平均觀看 | 中位數 | 最高觀看 | `<5` 觀看數 | 新增訂閱 | 平均完播% | Engaged% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        f"| 近 7 支 | {recent_7['rated_count']} | {_fmt(recent_7['avg_views'])} | {_fmt(recent_7['median_views'])} | {_fmt(recent_7['max_views'])} | {recent_7['low_views_count']} | {recent_7['subs']} | {_fmt(recent_7['avg_view_pct'], '%')} | {_fmt(recent_7['engaged_pct'], '%')} |",
        f"| 前 14 支 | {prev_14['rated_count']} | {_fmt(prev_14['avg_views'])} | {_fmt(prev_14['median_views'])} | {_fmt(prev_14['max_views'])} | {prev_14['low_views_count']} | {prev_14['subs']} | {_fmt(prev_14['avg_view_pct'], '%')} | {_fmt(prev_14['engaged_pct'], '%')} |",
        "",
        "#### 最近 5 支明細",
        "| 日期 | 觀看 | 讚 | 完播% | 系列 | 標題 |",
        "|---|---:|---:|---:|---|---|",
    ])
    for e in history[-5:]:
        lines.append(
            f"| {e.get('date', '-')} | {_fmt(e.get('views'))} | {_fmt(e.get('likes'))} | {_fmt(e.get('avg_view_pct'), '%')} | {e.get('series', '-')} | {e.get('title', '-')} |"
        )
    lines.append("")

    # Actionable takeaways
    lines.append("### 4. 今日檢討與待辦")
    all_notes = [f"- 🔴 {a}" for a in alerts] + [f"- 🟡 {w}" for w in warnings]
    if meta_health.get("configured") and meta_health.get("status") in ("warn", "error"):
        all_notes.append(
            "- 👉 **Meta 續期**：打開 https://developers.facebook.com/tools/explorer/ → 選 `Cloud Auto Poster` → `Generate Access Token`。"
        )
    if not all_notes:
        all_notes.append("- ✅ 目前無異常；可持續挑選單一體驗／留存率優化項目（例如縮短片長、強化前 1.5 秒鉤子或字幕細節）。")
    lines.extend(all_notes)
    lines.append("")

    return severity, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate daily AI Story monitoring & review report.")
    ap.add_argument("--date", default=datetime.now(TAIPEI).date().isoformat(), help="Taipei date YYYY-MM-DD")
    ap.add_argument("--history", type=Path, default=HISTORY_PATH)
    ap.add_argument("--attempts", type=Path, default=ATTEMPTS_PATH)
    ap.add_argument("--runs-json", type=Path, default=None, help="JSON file from `gh run list --json ...`")
    ap.add_argument("--issues-json", type=Path, default=None, help="JSON file from `gh issue list --json ...`")
    ap.add_argument("--check-meta", action="store_true", help="Query Meta debug_token for data-access days left")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "NTCloudy/ai-story-video"))
    ap.add_argument("--out", type=Path, default=None, help="Write Markdown report to this path")
    ap.add_argument("--severity-out", type=Path, default=None, help="Write severity ('ok'|'warn'|'error') to this path")
    args = ap.parse_args(argv)

    history = _load_json(args.history, [])
    attempts = _load_json(args.attempts, {})
    runs = _load_json(args.runs_json, []) if args.runs_json else []
    issues = _load_json(args.issues_json, []) if args.issues_json else []
    meta_health = check_meta_health() if args.check_meta else {"configured": False}

    severity, report = build_report(
        history,
        attempts,
        args.date,
        paused=_load_channel_paused(),
        runs=runs,
        open_issues=issues,
        meta_health=meta_health,
        repo=args.repo,
    )

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    else:
        print(report)

    if args.severity_out:
        args.severity_out.write_text(severity, encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())

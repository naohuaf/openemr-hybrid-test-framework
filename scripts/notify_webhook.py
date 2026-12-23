"""Send test execution summary to Feishu (Lark) or DingTalk webhook from allure-results."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import get_settings


def summarize_allure_results(results_dir: Path) -> dict:
    """Aggregate Allure result JSONs, deduplicating reruns by historyId (latest attempt wins)."""
    latest_by_case: dict[str, dict] = {}
    raw_attempts = 0
    total_ms = 0

    if results_dir.exists():
        for path in sorted(results_dir.glob("*-result.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            raw_attempts += 1
            start = int(data.get("start") or 0)
            stop = int(data.get("stop") or 0)
            if stop >= start:
                total_ms += stop - start

            key = data.get("historyId") or data.get("fullName") or path.stem
            prev = latest_by_case.get(key)
            if prev is None or stop >= int(prev.get("stop") or 0):
                latest_by_case[key] = data

    counts: Counter[str] = Counter()
    failed_names: list[str] = []
    for data in latest_by_case.values():
        status = data.get("status", "unknown")
        counts[status] += 1
        if status in ("failed", "broken"):
            failed_names.append(data.get("name", "unknown"))

    total = len(latest_by_case)
    passed = counts.get("passed", 0)
    reruns = max(raw_attempts - total, 0)
    pass_rate = round((passed / total) * 100, 1) if total else 0.0
    return {
        "total": total,
        "passed": passed,
        "failed": counts.get("failed", 0),
        "broken": counts.get("broken", 0),
        "skipped": counts.get("skipped", 0),
        "reruns": reruns,
        "pass_rate": pass_rate,
        "duration_s": round(total_ms / 1000.0, 2),
        "failed_names": failed_names[:10],
    }


def build_payload(webhook_url: str, summary: dict, report_url: str = "") -> dict:
    status_emoji = "PASS" if (summary["failed"] + summary["broken"]) == 0 else "FAIL"
    lines = [
        f"[{status_emoji}] OpenEMR Hybrid Automation Test Report",
        f"- Total: {summary['total']} | Passed: {summary['passed']} | Failed: {summary['failed']} | Broken: {summary['broken']} | Reruns: {summary['reruns']}",
        f"- Pass Rate: {summary['pass_rate']}% | Summed Case Time: {summary['duration_s']}s",
    ]
    if summary["failed_names"]:
        lines.append(f"- Failures: {', '.join(summary['failed_names'])}")
    if report_url:
        lines.append(f"- Report: {report_url}")
    text = "\n".join(lines)

    lower = webhook_url.lower()
    if "dingtalk.com" in lower:
        return {
            "msgtype": "markdown",
            "markdown": {"title": f"OpenEMR CI Report ({status_emoji})", "text": text},
        }
    return {"msg_type": "text", "content": {"text": text}}


def main() -> int:
    parser = argparse.ArgumentParser(description="Send Allure test summary to Feishu/DingTalk.")
    parser.add_argument("--dry-run", action="store_true", help="Print payload without sending HTTP.")
    parser.add_argument("--report-url", default=os.getenv("ALLURE_REPORT_URL", ""))
    args = parser.parse_args()

    settings = get_settings()
    summary = summarize_allure_results(ROOT / "allure-results")
    webhook_url = settings.webhook_url

    if args.dry_run:
        payload = build_payload(
            webhook_url or "https://open.feishu.cn/open-apis/bot/v2/hook/demo",
            summary,
            args.report_url,
        )
        print(json.dumps({"summary": summary, "payload": payload}, ensure_ascii=False, indent=2))
        return 0

    if not webhook_url:
        print("[SKIP] WEBHOOK_URL is not configured; skipping Feishu/DingTalk notification.")
        return 0

    payload = build_payload(webhook_url, summary, args.report_url)
    resp = requests.post(webhook_url, json=payload, timeout=15)
    if resp.status_code >= 400:
        print(f"[WARN] Webhook notification returned HTTP {resp.status_code}: {resp.text}")
    else:
        print(f"[OK] Webhook notification sent ({resp.status_code}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Post-processing CLI: scan allure-results for final failed tests and run optional AI triage."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import get_settings
from utils.ai_triage import triage_failure


def main() -> int:
    settings = get_settings()
    results_dir = ROOT / "allure-results"
    if not settings.openai_api_key:
        print("[SKIP] OPENAI_API_KEY is not configured; skipping AI failure triage.")
        return 0
    if not results_dir.exists():
        print("[SKIP] allure-results directory not found.")
        return 0

    # Keep only the latest attempt per historyId so passed reruns are not triaged as failures.
    latest_by_case: dict[str, tuple[Path, dict]] = {}
    for path in sorted(results_dir.glob("*-result.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        key = data.get("historyId") or data.get("fullName") or path.stem
        stop = int(data.get("stop") or 0)
        prev = latest_by_case.get(key)
        if prev is None or stop >= int(prev[1].get("stop") or 0):
            latest_by_case[key] = (path, data)

    failed_items = [
        (path, data)
        for path, data in latest_by_case.values()
        if data.get("status") in ("failed", "broken")
    ]
    if not failed_items:
        print("[OK] No final failed/broken tests in allure-results; AI triage not needed.")
        return 0

    summary_lines = ["# AI Failure Triage Summary\n"]
    for path, data in failed_items:
        name = data.get("fullName") or data.get("name", path.name)
        details = data.get("statusDetails") or {}
        trace_text = f"{details.get('message', '')}\n{details.get('trace', '')}".strip()

        trace_zip = None
        for att in data.get("attachments", []):
            if str(att.get("source", "")).endswith(".zip"):
                candidate = results_dir / att["source"]
                if candidate.exists():
                    trace_zip = candidate
                    break

        triage = triage_failure(
            test_name=name,
            traceback_text=trace_text,
            trace_path=trace_zip,
            settings=settings,
        )
        if triage:
            summary_lines.append(f"## {name}\n{triage.to_markdown()}\n")
            print(f"[AI TRIAGE] {name} -> {triage.category}: {triage.root_cause}")

    out_path = results_dir / "ai-triage-summary.md"
    out_path.write_text("\n".join(summary_lines), encoding="utf-8")
    print(f"[OK] Saved AI triage summary to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

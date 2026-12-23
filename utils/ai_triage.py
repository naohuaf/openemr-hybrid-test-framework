"""Optional AI-assisted failure triage via OpenAI-compatible Chat Completions API (e.g. DeepSeek)."""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from config.settings import Settings, get_settings

CATEGORIES = ("定位器变更", "环境超时", "接口异常", "业务断言失败")


@dataclass(frozen=True)
class TriageResult:
    category: str
    root_cause: str
    suggested_fix: str
    raw_model: str

    def to_markdown(self) -> str:
        return (
            f"### AI Failure Triage ({self.raw_model})\n"
            f"- **归因分类**: `{self.category}`\n"
            f"- **根因分析**: {self.root_cause}\n"
            f"- **排查建议**: {self.suggested_fix}\n"
        )


def extract_trace_summary(trace_path: Path | None, max_events: int = 15) -> str:
    """Extract a concise summary of recent actions/errors from a Playwright trace .zip."""
    if not trace_path or not trace_path.exists():
        return "No Playwright trace available."

    lines: list[str] = []
    try:
        with zipfile.ZipFile(trace_path, "r") as zf:
            trace_files = [n for n in zf.namelist() if n.endswith(".trace")]
            for name in trace_files[:2]:
                content = zf.read(name).decode("utf-8", errors="ignore").splitlines()
                for raw in content[-120:]:
                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type", "")
                    if etype in ("before", "error", "console") or event.get("error"):
                        api_name = event.get("apiName") or event.get("method") or etype
                        err = event.get("error", {})
                        err_msg = err.get("message") if isinstance(err, dict) else str(err or "")
                        selector = (event.get("params") or {}).get("selector", "")
                        entry = f"[{etype}] {api_name} {selector} {err_msg}".strip()
                        if entry:
                            lines.append(entry[:220])
    except Exception as exc:  # noqa: BLE001
        return f"Failed to parse trace zip: {exc}"

    return "\n".join(lines[-max_events:]) if lines else "Trace parsed with no error entries."


def triage_failure(
    *,
    test_name: str,
    traceback_text: str,
    trace_path: Path | None = None,
    api_logs: list[dict[str, Any]] | None = None,
    settings: Settings | None = None,
) -> TriageResult | None:
    """Classify a test failure via OpenAI-compatible API; returns None if OPENAI_API_KEY is unset."""
    cfg = settings or get_settings()
    if not cfg.openai_api_key:
        return None

    trace_summary = extract_trace_summary(trace_path)
    api_summary = json.dumps((api_logs or [])[-5:], ensure_ascii=False, indent=2)
    prompt = (
        "你是资深软件测试开发工程师（SDET）。请根据以下自动化测试失败上下文，"
        f"将失败归类到以下四个固定分类之一：{', '.join(CATEGORIES)}。\n"
        "请严格返回 JSON 对象，包含字段：category、root_cause、suggested_fix（均使用简洁中文）。\n\n"
        f"测试用例: {test_name}\n\n"
        f"错误堆栈/断言:\n{traceback_text[-2500:]}\n\n"
        f"Playwright Trace 摘要:\n{trace_summary}\n\n"
        f"最近接口日志:\n{api_summary[:1500]}"
    )

    try:
        resp = requests.post(
            f"{cfg.openai_base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {cfg.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": cfg.openai_model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "输出严格 JSON，不要包含额外解释文本。"},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        content = resp.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        category = parsed.get("category", "业务断言失败")
        if category not in CATEGORIES:
            category = "业务断言失败"
        return TriageResult(
            category=category,
            root_cause=str(parsed.get("root_cause", "未提供根因")),
            suggested_fix=str(parsed.get("suggested_fix", "请结合 Trace 与日志进一步排查")),
            raw_model=cfg.openai_model,
        )
    except Exception:  # noqa: BLE001
        return None

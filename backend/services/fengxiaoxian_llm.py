from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from . import fengxiaoxian_answer_builder

try:
    from dotenv import load_dotenv
except Exception:  # noqa: BLE001
    load_dotenv = None  # type: ignore[assignment]


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROMPT_PATH = PROJECT_ROOT / "prompts" / "fengxiaoxian_chat_prompt.md"
ENV_PATH = BACKEND_ROOT / ".env"
ENV_KEYS = (
    "FENGXIAOXIAN_LLM_BASE_URL",
    "FENGXIAOXIAN_LLM_API_KEY",
    "FENGXIAOXIAN_LLM_MODEL",
)
TIMEOUT_ENV_KEY = "FENGXIAOXIAN_LLM_TIMEOUT_SECONDS"
LAST_LLM_STATUS = "not_called"
LAST_LLM_ERROR: str | None = None
LAST_LLM_CALLED_AT: str | None = None
LAST_TOKEN_USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def _load_env() -> None:
    if load_dotenv is not None:
        load_dotenv(ENV_PATH, override=False)


_load_env()

BLOCKED_KEYS = {
    "password",
    "passwd",
    "api_key",
    "secret",
    "token",
    "traceback",
    "stack",
    "raw_dataframe",
    "connection_string",
}

TECH_WORDS = {
    "mock": "模拟结果",
    "fallback": "降级结果",
    "backend_fallback": "降级结果",
    "frontend_fallback": "降级结果",
    "runtime": "运行过程",
    "adapter": "适配层",
    "debug": "调试信息",
    "traceback": "错误详情",
    "PredictionRecord": "历史预测记录",
    "ErrorCase": "偏差案例",
    "API": "接口",
    "JSON": "结构化数据",
    "prompt": "提示词",
    "chain": "链路",
}


def _zero_usage() -> dict[str, int]:
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _template_answer(
    question: str,
    intent: str,
    tool_result: dict[str, Any],
    context: dict[str, Any] | None,
    reason: str | None,
    *,
    llm_called: bool = False,
    llm_skip_reason: str | None = None,
    token_usage: dict[str, int] | None = None,
) -> dict[str, Any]:
    base = fengxiaoxian_answer_builder.build_answer(intent, context or {}, tool_result or {})
    return {
        "source": "template",
        "answer": base.get("answer") or "当前数据不足，暂无法给出确定判断。",
        "confidence": base.get("confidence") or "low",
        "evidence": base.get("evidence") or [],
        "warning": base.get("warning"),
        "llm_fallback_reason": reason,
        "llm_called": llm_called,
        "llm_skip_reason": llm_skip_reason,
        "token_usage": token_usage or _zero_usage(),
    }


def _env_snapshot() -> dict[str, Any]:
    _load_env()
    base_url = (os.getenv("FENGXIAOXIAN_LLM_BASE_URL") or "").strip().rstrip("/")
    api_key = (os.getenv("FENGXIAOXIAN_LLM_API_KEY") or "").strip()
    model = (os.getenv("FENGXIAOXIAN_LLM_MODEL") or "").strip()
    timeout_raw = (os.getenv(TIMEOUT_ENV_KEY) or "").strip()
    try:
        timeout = max(1, int(timeout_raw or "30"))
    except ValueError:
        timeout = 30
    configured_values = {
        "FENGXIAOXIAN_LLM_BASE_URL": base_url,
        "FENGXIAOXIAN_LLM_API_KEY": api_key,
        "FENGXIAOXIAN_LLM_MODEL": model,
    }
    missing = [key for key, value in configured_values.items() if not value]
    return {
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "timeout": timeout,
        "timeout_configured": bool(timeout_raw),
        "missing_config_keys": missing,
        "missing_optional_config_keys": [] if timeout_raw else [TIMEOUT_ENV_KEY],
        "configured": not missing,
    }


def _missing_config_message(missing: list[str]) -> str:
    if not missing:
        return "LLM 未配置"
    return "LLM 未配置：缺少 " + "、".join(missing)


def _safe_error_summary(exc: BaseException | str) -> str:
    text = str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            body = ""
        text = f"HTTPError {exc.code}: {body or exc.reason}"
    elif not isinstance(exc, str):
        text = f"{type(exc).__name__}: {exc}"
    api_key = (os.getenv("FENGXIAOXIAN_LLM_API_KEY") or "").strip()
    if api_key:
        text = text.replace(api_key, "[redacted_api_key]")
    text = re.sub(r"(Bearer\\s+)[A-Za-z0-9._\\-]+", r"\\1[redacted_api_key]", text)
    if len(text) > 500:
        text = text[:500] + "...[已截断]"
    return text


def _env_config() -> tuple[str, str, str, int] | None:
    snapshot = _env_snapshot()
    if not snapshot["configured"]:
        return None
    return snapshot["base_url"], snapshot["api_key"], snapshot["model"], snapshot["timeout"]


def llm_config_status() -> dict[str, Any]:
    snapshot = _env_snapshot()
    missing = list(snapshot["missing_config_keys"])
    optional_missing = list(snapshot["missing_optional_config_keys"])
    return {
        "llm_configured": bool(snapshot["configured"]),
        "llm_base_url_configured": bool(snapshot["base_url"]),
        "llm_api_key_configured": bool(snapshot["api_key"]),
        "llm_model_configured": bool(snapshot["model"]),
        "llm_model": snapshot["model"] if snapshot["model"] else "",
        "llm_timeout_configured": bool(snapshot["timeout_configured"]),
        "missing_config_keys": missing,
        "missing_optional_config_keys": optional_missing,
        "last_llm_status": "skipped" if missing and LAST_LLM_STATUS == "not_called" else LAST_LLM_STATUS,
        "last_llm_error": _missing_config_message(missing) if missing and LAST_LLM_ERROR is None else LAST_LLM_ERROR,
        "last_llm_called_at": LAST_LLM_CALLED_AT,
        "last_token_usage": dict(LAST_TOKEN_USAGE),
    }


def _prompt_text() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "你是风小险，只能基于 tool_result 用中文做业务化解释，输出 JSON。"


def _sanitize(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "[内容过深，已省略]"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in BLOCKED_KEYS:
                continue
            out[key_text] = _sanitize(item, depth + 1)
        return out
    if isinstance(value, list):
        return [_sanitize(item, depth + 1) for item in value[:80]]
    if isinstance(value, str):
        text = value
        for src, dst in TECH_WORDS.items():
            text = text.replace(src, dst)
        if len(text) > 1200:
            return text[:1200] + "...[已截断]"
        return text
    return value


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return text


def _parse_llm_json(content: str) -> dict[str, Any]:
    cleaned = _strip_code_fence(content)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("LLM response is not a JSON object")
    return value


def _normalize_evidence(evidence: Any) -> list[dict[str, Any]]:
    if not isinstance(evidence, list):
        return []
    normalized = []
    for item in evidence[:5]:
        if not isinstance(item, dict):
            continue
        normalized.append(
            {
                "title": str(item.get("title") or item.get("type") or "依据"),
                "summary": str(item.get("content") or item.get("summary") or ""),
                "source": str(item.get("source") or ""),
                "url": item.get("url"),
            }
        )
    return normalized


def _clean_answer(text: Any) -> str:
    answer = str(text or "")
    for src, dst in TECH_WORDS.items():
        answer = answer.replace(src, dst)
    return answer.strip()


def _status_indicates_no_data(tool_result: dict[str, Any]) -> bool:
    status = str(tool_result.get("status") or "")
    if status in {"insufficient_data", "unknown", "error", "failed"}:
        return True
    if not tool_result:
        return True
    return False


def _normalize_usage(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return _zero_usage()
    return {
        "prompt_tokens": int(value.get("prompt_tokens") or 0),
        "completion_tokens": int(value.get("completion_tokens") or 0),
        "total_tokens": int(value.get("total_tokens") or 0),
    }


def _chat_completion(
    base_url: str,
    api_key: str,
    model: str,
    timeout: int,
    messages: list[dict[str, str]],
    *,
    json_response: bool = True,
) -> tuple[str, dict[str, int]]:
    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
    }
    if json_response:
        body["response_format"] = {"type": "json_object"}

    def send(request_body: dict[str, Any]) -> tuple[str, dict[str, int]]:
        payload = json.dumps(request_body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            response_body = json.loads(response.read().decode("utf-8"))
        return str(response_body["choices"][0]["message"]["content"]), _normalize_usage(response_body.get("usage"))

    try:
        return send(body)
    except urllib.error.HTTPError as exc:
        if json_response and exc.code in {400, 422}:
            fallback_body = dict(body)
            fallback_body.pop("response_format", None)
            return send(fallback_body)
        raise


def generate_business_answer(
    question: str,
    intent: str,
    tool_result: dict[str, Any],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    global LAST_LLM_CALLED_AT, LAST_LLM_ERROR, LAST_LLM_STATUS, LAST_TOKEN_USAGE
    context = context or {}
    if not tool_result:
        LAST_LLM_STATUS = "skipped"
        LAST_LLM_ERROR = "tool_result 为空"
        LAST_TOKEN_USAGE = _zero_usage()
        return _template_answer(
            question,
            intent,
            tool_result,
            context,
            None,
            llm_called=False,
            llm_skip_reason="tool_result 为空，未调用 LLM",
        )

    # 数据不足时优先使用确定性的模板回答，避免模型补充不存在的数据。
    if _status_indicates_no_data(tool_result):
        LAST_LLM_STATUS = "skipped"
        LAST_LLM_ERROR = "工具结果数据不足"
        LAST_TOKEN_USAGE = _zero_usage()
        return _template_answer(
            question,
            intent,
            tool_result,
            context,
            None,
            llm_called=False,
            llm_skip_reason="工具结果数据不足或工具失败，未调用 LLM",
        )

    config = _env_config()
    if config is None:
        missing = list(_env_snapshot()["missing_config_keys"])
        message = _missing_config_message(missing)
        LAST_LLM_STATUS = "skipped"
        LAST_LLM_ERROR = message
        LAST_TOKEN_USAGE = _zero_usage()
        return _template_answer(
            question,
            intent,
            tool_result,
            context,
            None,
            llm_called=False,
            llm_skip_reason=message,
        )

    base_url, api_key, model, timeout = config
    llm_input = {
        "question": question,
        "intent": intent,
        "page_context": context.get("page_context"),
        "tool_result": _sanitize(tool_result),
        "business_context": {
            "province": context.get("province"),
            "date": context.get("date"),
            "timepoint": context.get("timepoint"),
            "current_page": context.get("page_context"),
        },
    }
    messages = [
        {"role": "system", "content": _prompt_text()},
        {"role": "user", "content": json.dumps(llm_input, ensure_ascii=False)},
    ]

    LAST_LLM_CALLED_AT = _now_iso()
    try:
        content, token_usage = _chat_completion(base_url, api_key, model, timeout, messages)
        parsed = _parse_llm_json(content)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
        safe_error = _safe_error_summary(exc)
        LAST_LLM_STATUS = "failed"
        LAST_LLM_ERROR = safe_error
        LAST_TOKEN_USAGE = _zero_usage()
        return _template_answer(
            question,
            intent,
            tool_result,
            context,
            safe_error,
            llm_called=True,
            llm_skip_reason=None,
        )

    answer = _clean_answer(parsed.get("answer"))
    if not answer:
        LAST_LLM_STATUS = "failed"
        LAST_LLM_ERROR = "LLM 返回内容为空"
        LAST_TOKEN_USAGE = token_usage
        return _template_answer(
            question,
            intent,
            tool_result,
            context,
            "LLM 返回内容为空",
            llm_called=True,
            llm_skip_reason=None,
            token_usage=token_usage,
        )
    if intent == "strategy" and "不直接替代人工交易决策" not in answer:
        answer = f"{answer}\n\n以上为风险辅助分析，不直接替代人工交易决策。"
    confidence = str(parsed.get("confidence") or "medium")
    if confidence not in {"high", "medium", "low"}:
        confidence = "medium"
    LAST_LLM_STATUS = "success"
    LAST_LLM_ERROR = None
    LAST_TOKEN_USAGE = token_usage
    return {
        "source": "llm",
        "answer": answer,
        "confidence": confidence,
        "evidence": _normalize_evidence(parsed.get("evidence")),
        "warning": _clean_answer(parsed.get("warning")),
        "llm_fallback_reason": None,
        "llm_called": True,
        "llm_skip_reason": None,
        "token_usage": token_usage,
    }


def test_llm(message: str) -> dict[str, Any]:
    global LAST_LLM_CALLED_AT, LAST_LLM_ERROR, LAST_LLM_STATUS, LAST_TOKEN_USAGE
    config = _env_config()
    snapshot = _env_snapshot()
    model = str(snapshot["model"] or "")
    if config is None:
        missing = list(snapshot["missing_config_keys"])
        error = _missing_config_message(missing)
        LAST_LLM_STATUS = "skipped"
        LAST_LLM_ERROR = error
        LAST_TOKEN_USAGE = _zero_usage()
        return {
            "configured": False,
            "success": False,
            "model": model,
            "answer": "",
            "error": error,
            "missing_config_keys": missing,
            "missing_optional_config_keys": list(snapshot["missing_optional_config_keys"]),
            "token_usage": _zero_usage(),
        }
    base_url, api_key, model, timeout = config
    messages = [
        {"role": "system", "content": "你是风小险。请输出 JSON，字段为 answer。"},
        {"role": "user", "content": json.dumps({"message": message}, ensure_ascii=False)},
    ]
    LAST_LLM_CALLED_AT = _now_iso()
    try:
        content, usage = _chat_completion(base_url, api_key, model, timeout, messages, json_response=True)
        parsed = _parse_llm_json(content)
        answer = _clean_answer(parsed.get("answer") or content)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
        safe_error = _safe_error_summary(exc)
        LAST_LLM_STATUS = "failed"
        LAST_LLM_ERROR = safe_error
        LAST_TOKEN_USAGE = _zero_usage()
        return {
            "configured": True,
            "success": False,
            "model": model,
            "answer": "",
            "error": safe_error,
            "missing_config_keys": [],
            "missing_optional_config_keys": list(snapshot["missing_optional_config_keys"]),
            "token_usage": _zero_usage(),
        }
    LAST_LLM_STATUS = "success"
    LAST_LLM_ERROR = None
    LAST_TOKEN_USAGE = usage
    return {
        "configured": True,
        "success": True,
        "model": model,
        "answer": answer,
        "error": None,
        "missing_config_keys": [],
        "missing_optional_config_keys": list(snapshot["missing_optional_config_keys"]),
        "token_usage": usage,
    }

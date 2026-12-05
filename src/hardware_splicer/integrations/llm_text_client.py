"""Unified text LLM entry: disk cache, usage ledger and a provider chain.

Default chain: Claude through Claude Code on the owner's plan, then agy (Gemini on the Google AI Pro plan); both are flat
subscriptions with no per-call bill. Qwen (Alibaba DashScope) bills pay-as-you-go and runs only when
HARDWARE_SPLICER_LLM_PROVIDER names it explicitly (owner, 5 Dec 2026: no more Alibaba spend).
"""

from __future__ import annotations

import os
from .copilot_cli_text_client import call_copilot_cli_chat, copilot_cli_configured
from typing import Any, Dict, List, Optional

from ..env_local import load_env_local
from ..llm_response_cache import cache_enabled, cache_key, read_cached_response, write_cached_response
from ..text_usage_ledger import record_text_usage
from .agy_text_client import agy_configured, agy_model, call_agy_chat
from .claude_cli_text_client import call_claude_cli_chat, claude_cli_configured, claude_model
from .qwen_model_policy import QwenTextStage, qwen_text_model_candidates
from .qwen_text_client import _call_qwen_http, qwen_configured


def llm_provider_mode() -> str:
    load_env_local()
    raw = str(os.getenv("HARDWARE_SPLICER_LLM_PROVIDER") or "claude_then_agy").strip().lower()
    if raw in {"qwen", "agy", "qwen_then_agy", "agy_then_qwen", "copilot_cli", "claude_cli", "claude_then_agy"}:
        return raw
    return "claude_then_agy"


def llm_configured() -> bool:
    load_env_local()
    chain = _provider_chain()
    return any({"qwen": qwen_configured, "agy": agy_configured, "copilot_cli": copilot_cli_configured,
                "claude_cli": claude_cli_configured}[p]() for p in chain)


def _provider_chain() -> List[str]:
    mode = llm_provider_mode()
    if mode == "copilot_cli":
        return ["copilot_cli"]
    if mode == "qwen":
        return ["qwen"]
    if mode == "agy":
        return ["agy"]
    if mode == "agy_then_qwen":
        return ["agy", "qwen"]
    if mode == "qwen_then_agy":
        return ["qwen", "agy"]
    if mode == "claude_cli":
        return ["claude_cli"]
    return ["claude_cli", "agy"]


def _should_try_next_provider(result: Dict[str, Any]) -> bool:
    if result.get("ok"):
        return False
    err = str(result.get("error") or "")
    if err in {"missing_api_key", "agy_unavailable", "agy_spawn_failed"}:
        return True
    if err == "qwen_http_error":
        status = int(result.get("status") or 0)
        detail = str(result.get("detail") or "").lower()
        if status in {402, 403, 404, 429}:
            return True
        if "quota" in detail or "allocationquota" in detail or "free tier" in detail:
            return True
    if err in {"agy_timeout", "agy_nonzero_exit", "agy_empty_response"}:
        return True
    if err.startswith("claude_cli_"):  # unavailable, usage limit reached, timeout or a bad reply: try the next plan
        return True
    return False


def call_llm_chat(
    prompt: str,
    *,
    model: str | None = None,
    stage: str | QwenTextStage | None = None,
    temperature: float = 0,
    json_mode: bool = False,
    timeout_s: int = 90,
    system: str | None = None,
) -> Dict[str, Any]:
    load_env_local()
    stage_name = str(stage or "general")
    providers = _provider_chain()
    qwen_models = qwen_text_model_candidates(model, stage=stage) if ("qwen" in providers and qwen_configured()) else []
    primary_model = qwen_models[0] if qwen_models else str(model or ("auto" if providers == ["copilot_cli"] else agy_model()))

    last_error: Dict[str, Any] = {"ok": False, "error": "no_llm_provider"}
    for index, provider in enumerate(providers):
        if provider == "copilot_cli":
            selected_probe = str(model or "auto")
        elif provider == "claude_cli":
            selected_probe = claude_model(model)
        elif provider == "qwen":
            selected_probe = primary_model
        else:
            selected_probe = agy_model(model)

        key = cache_key(
            stage=stage_name,
            prompt=prompt,
            system=system,
            model=selected_probe,
            temperature=temperature,
            json_mode=json_mode,
            provider=provider,
        )
        if cache_enabled():
            cached = read_cached_response(key)
            if cached:
                record_text_usage(
                    provider=str(cached.get("provider") or provider),
                    model=str(cached.get("model") or selected_probe),
                    stage=stage_name,
                    usage=cached.get("usage") or {},
                    cached=True,
                    prompt_excerpt=prompt,
                )
                return {**cached, "cached": True, "cache_key": key}

        if provider == "claude_cli":
            result = call_claude_cli_chat(prompt, model=model, stage=stage_name, temperature=temperature,
                                          json_mode=json_mode, timeout_s=max(timeout_s, 120), system=system)
            selected_model = str(result.get("model") or selected_probe)
        elif provider == "copilot_cli":
            result = call_copilot_cli_chat(prompt, model=model, stage=stage_name, temperature=temperature, json_mode=json_mode, timeout_s=timeout_s, system=system)
            selected_model = str(result.get("model") or selected_probe)
        elif provider == "qwen":
            if not qwen_configured():
                last_error = {"ok": False, "error": "missing_api_key", "message": "Set DASHSCOPE_API_KEY or QWEN_API_KEY."}
                if index < len(providers) - 1:
                    continue
                return last_error
            result = _call_qwen_http(
                prompt,
                model=model,
                stage=stage,
                temperature=temperature,
                json_mode=json_mode,
                timeout_s=timeout_s,
                system=system,
            )
            selected_model = str(result.get("model") or primary_model)
        elif provider == "agy":
            if not agy_configured():
                last_error = {
                    "ok": False,
                    "error": "agy_unavailable",
                    "message": "agy CLI not on PATH.",
                }
                if index < len(providers) - 1:
                    continue
                return last_error
            agy_timeout = int(os.getenv("HARDWARE_SPLICER_AGY_TIMEOUT_S") or 600)
            result = call_agy_chat(
                prompt,
                model=model if provider == "agy" and model else None,
                temperature=temperature,
                json_mode=json_mode,
                timeout_s=max(timeout_s, agy_timeout),
                system=system,
            )
            selected_model = str(result.get("model") or selected_probe)
        else:
            continue

        key = cache_key(
            stage=stage_name,
            prompt=prompt,
            system=system,
            model=selected_model,
            temperature=temperature,
            json_mode=json_mode,
            provider=provider,
        )

        if result.get("ok"):
            write_cached_response(
                key,
                result,
                meta={"stage": stage_name, "provider": provider, "model": selected_model},
            )
            record_text_usage(
                provider=str(result.get("provider") or provider),
                model=selected_model,
                stage=stage_name,
                usage=result.get("usage") or {},
                cached=False,
                prompt_excerpt=prompt,
            )
            return {**result, "cached": False, "cache_key": key}

        last_error = result
        if index < len(providers) - 1 and _should_try_next_provider(result):
            last_error = {**result, "fallback_attempted": providers[index + 1 :]}
            continue
        return result

    return last_error

"""No DashScope call may use a model that can bill pay-as-you-go (owner rule, 26 Nov 2026).

On 24-25 Nov 2026 calls to Kimi, GLM, DeepSeek and qwen4-max through the Alibaba key cost
US$67.42: those models have no Stop-on-Exhaust switch, so they bill once free quota is gone.
"""

from __future__ import annotations

import urllib.request

import pytest

from hardware_splicer.integrations import qwen_text_client
from hardware_splicer.integrations.qwen_model_policy import (
    FREE_ONLY_MODELS,
    PaidModelRefused,
    is_free_only_model,
    qwen_text_model_candidates,
    qwen_vision_model_candidates,
    is_alibaba_endpoint,
    require_free_only_model,
)

MODELS_THAT_BILLED = (
    "kimi-k3.1-pro",
    "kimi-k3",
    "kimi-k2.7-code",
    "glm-5.3",
    "deepseek-v4.1-flash-1017",
    "deepseek-v4-pro-0813",
    "qwen4-max",
)


@pytest.mark.parametrize("model", MODELS_THAT_BILLED + ("qwen-turbo", "qwen3-vl-flash", "deepseek-v3.2", ""))
def test_models_that_can_bill_are_refused(model: str) -> None:
    assert not is_free_only_model(model)
    with pytest.raises(PaidModelRefused):
        require_free_only_model(model)


def test_billing_models_are_not_on_the_list() -> None:
    assert not FREE_ONLY_MODELS.intersection(MODELS_THAT_BILLED)


def test_environment_cannot_add_a_paid_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_TEXT_MODEL", "kimi-k3.1-pro")
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_TEXT_MODEL_ROTATION", "kimi-k3.1-pro,glm-5.3,qwen-flash")
    candidates = qwen_text_model_candidates()
    assert candidates and all(is_free_only_model(m) for m in candidates)
    assert "kimi-k3.1-pro" not in candidates and "glm-5.3" not in candidates
    assert qwen_text_model_candidates("qwen4-max")[0] != "qwen4-max"


@pytest.mark.parametrize("stage", ["salvage", "build_pick", "module_pick", "compose", "compose_retry", "workshop", "narrative", "general"])
def test_every_text_stage_only_offers_free_only_models(stage: str) -> None:
    assert all(is_free_only_model(m) for m in qwen_text_model_candidates(stage=stage))


@pytest.mark.parametrize("stage", ["board", "ocr", "escalation", "general"])
def test_every_vision_stage_only_offers_free_only_models(stage: str) -> None:
    assert all(is_free_only_model(m) for m in qwen_vision_model_candidates(stage=stage))


@pytest.fixture(autouse=True)
def _alibaba_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the text slot to DashScope, whatever the local .env.local says."""
    import os

    monkeypatch.setattr("hardware_splicer.integrations.qwen_model_policy.load_env_local", lambda: False)
    for key in list(os.environ):
        if key.startswith(("HARDWARE_SPLICER_QWEN_", "QWEN_")) and not key.endswith("_KEY"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_BASE_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1")


def test_alibaba_endpoints_are_recognised() -> None:
    assert is_alibaba_endpoint(None)
    assert is_alibaba_endpoint("https://dashscope-intl.aliyuncs.com/compatible-mode/v1")
    assert is_alibaba_endpoint("https://dashscope.aliyuncs.com/compatible-mode/v1")
    assert not is_alibaba_endpoint("https://api.deepseek.com")


def test_a_non_alibaba_endpoint_in_the_same_slot_is_not_filtered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_TEXT_MODEL", "deepseek-chat")
    monkeypatch.setenv("HARDWARE_SPLICER_QWEN_TEXT_MODEL_ROTATION", "deepseek-chat")
    assert qwen_text_model_candidates()[0] == "deepseek-chat"
    assert require_free_only_model("deepseek-chat", base_url="https://api.deepseek.com") == "deepseek-chat"


def test_text_client_sends_nothing_when_only_paid_models_are_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qwen_text_client, "qwen_api_key", lambda: "test-key")
    monkeypatch.setattr(qwen_text_client, "qwen_text_model_candidates", lambda *a, **k: [])

    def no_network(*_a, **_k):
        raise AssertionError("a request was sent")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    result = qwen_text_client._call_qwen_http("ping", model="kimi-k3.1-pro")
    assert result["ok"] is False and result["error"] == "no_free_only_model"


def test_text_client_refuses_a_paid_model_at_send_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qwen_text_client, "qwen_api_key", lambda: "test-key")
    monkeypatch.setattr(qwen_text_client, "qwen_text_model_candidates", lambda *a, **k: ["glm-5.3"])

    def no_network(*_a, **_k):
        raise AssertionError("a request was sent")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    result = qwen_text_client._call_qwen_http("ping")
    assert result["ok"] is False and result["error"] == "paid_model_refused"


def test_vision_client_refuses_a_paid_model_at_send_time(monkeypatch: pytest.MonkeyPatch) -> None:
    from hardware_splicer import vision_evidence_assistant as vea

    monkeypatch.setattr(vea, "_qwen_vision_model_candidates", lambda config: ["qwen3-vl-flash-2026-01-22"])
    monkeypatch.setattr(vea, "_provider_api_key", lambda config, provider: "test-key")

    def no_network(*_a, **_k):
        raise AssertionError("a request was sent")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    with pytest.raises(vea.VisionAssistantError):
        vea._call_qwen_vision({}, [], {"timeout_s": 5})

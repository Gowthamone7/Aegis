"""
Unit tests for EKA AI Model Provider Abstraction Layer (Phase 2)
Tests Groq, Ollama, Offline providers, fallback behavior, and secret redaction.
"""
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
from eka.agents import reasoning_agent
from eka.providers import (
    BaseModelProvider,
    LLMResponse,
    OfflineModelProvider,
    GroqModelProvider,
    OllamaModelProvider,
    get_model_provider,
)
from eka.providers.base import redact_secrets_from_log, parse_structured_json
from eka.llm import get_llm


def test_base_provider_protocol():
    """Verify that all concrete providers inherit from BaseModelProvider."""
    offline = OfflineModelProvider()
    groq = GroqModelProvider()
    ollama = OllamaModelProvider()

    assert isinstance(offline, BaseModelProvider)
    assert isinstance(groq, BaseModelProvider)
    assert isinstance(ollama, BaseModelProvider)

    assert offline.provider_name == "offline"
    assert groq.provider_name == "groq"
    assert ollama.provider_name == "ollama"


def test_offline_provider_analysis():
    """Verify offline provider rule matching and confidence bounds."""
    provider = OfflineModelProvider()
    
    # 1. OOM failure
    oom_log = "FATAL: java.lang.OutOfMemoryError: Java heap space"
    res = provider.analyze("", oom_log)
    assert isinstance(res, LLMResponse)
    assert res.pattern_id == "oom"
    assert res.confidence >= 0.50
    assert "heap" in res.diagnosis.lower()

    # 2. Port conflict
    port_log = "Error: listen EADDRINUSE: address already in use :::8080"
    res_port = provider.analyze("", port_log)
    assert res_port.pattern_id == "port_conflict"
    assert "port" in res_port.diagnosis.lower()

    # 3. Unknown failure
    unknown_log = "Random non-matching system text"
    res_unk = provider.analyze("", unknown_log)
    assert res_unk.pattern_id == "unknown"
    assert res_unk.confidence == 0.0


def test_offline_provider_diagnose_with_chunks():
    """Verify diagnose_sync() binds citations and sets confidence."""
    provider = OfflineModelProvider()
    chunks = [
        {"id": "pattern_oom", "text": "Runbook OOM fix", "metadata": {"pdf_name": "oom_runbook.pdf", "page": 4}, "score": 0.91}
    ]
    res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", chunks, {})
    assert len(res.citations) == 1
    assert "oom_runbook.pdf" in res.citations[0]
    assert "Page 4" in res.citations[0]
    assert res.confidence >= 0.85


def test_groq_fallback_when_unconfigured():
    """Verify Groq provider cleanly falls back to offline when API key is missing."""
    provider = GroqModelProvider(api_key="")
    chunks = [{"id": "oom", "text": "Heap info", "metadata": {"page": 2}, "score": 0.88}]
    res = provider.diagnose_sync("acme", "OutOfMemoryError in build", chunks, {})
    assert isinstance(res, LLMResponse)
    assert res.pattern_id == "oom"
    assert res.provider == "offline"
    assert res.fallback_used is True


def test_ollama_fallback_when_daemon_unreachable():
    """Verify Ollama provider gracefully falls back to offline when local daemon is not running."""
    # Point to an unreachable port
    provider = OllamaModelProvider(base_url="http://127.0.0.1:54321", timeout=0.5, max_retries=1)
    res = provider.diagnose_sync("acme", "FATAL: java.lang.OutOfMemoryError", [], {})
    assert isinstance(res, LLMResponse)
    assert res.pattern_id == "oom"
    assert res.provider == "offline"
    assert res.fallback_used is True


def test_secret_redaction_in_provider_logs():
    """Verify API keys and bearer tokens are redacted from logs."""
    dirty_log = "Error sending request with Bearer eyJhbGciOiJIUzI1NiJ9 and key gsk_1234567890abcdef and ghp_token1234567890"
    cleaned = redact_secrets_from_log(dirty_log)
    assert "eyJhbGci" not in cleaned
    assert "gsk_1234567890" not in cleaned
    assert "ghp_token1234567890" not in cleaned
    assert "[REDACTED]" in cleaned


def test_parse_structured_json():
    """Verify JSON extractor handles markdown code blocks and raw JSON."""
    markdown_wrapped = "```json\n{\"diagnosis\": \"Heap leak\", \"confidence\": 0.89}\n```"
    parsed = parse_structured_json(markdown_wrapped)
    assert parsed["diagnosis"] == "Heap leak"
    assert parsed["confidence"] == 0.89

    raw = "{\"diagnosis\": \"Direct test\"}"
    parsed_raw = parse_structured_json(raw)
    assert parsed_raw["diagnosis"] == "Direct test"


def test_factory_and_agent_decoupling():
    """Verify factory returns BaseModelProvider instance without caller coupling."""
    provider_off = get_model_provider("offline")
    assert provider_off.provider_name == "offline"

    provider_ollama = get_model_provider("ollama")
    assert provider_ollama.provider_name == "ollama"

    provider_groq = get_model_provider("groq")
    assert provider_groq.provider_name == "groq"

    # get_llm() returns BaseModelProvider
    llm = get_llm()
    assert isinstance(llm, BaseModelProvider)


# ─────────────────────────────────────────────────────────────────────────────
# Phase AI-2 Mocked Live-Inference & Fallback Tests (Offline CI-Safe)
# ─────────────────────────────────────────────────────────────────────────────

def _make_async_client_mock(post_side_effect):
    client = MagicMock()
    client.post = AsyncMock(side_effect=post_side_effect)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=client)
    cm.__aexit__ = AsyncMock(return_value=None)
    return cm, client


def test_groq_diagnose_sync_live_path():
    payload = {
        "choices": [{
            "message": {
                "content": json.dumps({
                    "diagnosis": "JVM heap exhausted during order loading.",
                    "pattern_id": "oom",
                    "confidence": 0.91,
                    "fix_description": "Set -Xmx2g in JAVA_OPTS.",
                    "citations": ["acme-oom-001"],
                })
            }
        }]
    }
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    cm, client = _make_async_client_mock([httpx.Response(200, json=payload, request=req)])

    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", model="llama-3.3-70b-versatile", max_retries=1)
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError: Java heap space", [], {})

    assert res.provider == "groq"
    assert res.model == "llama-3.3-70b-versatile"
    assert res.fallback_used is False
    assert res.pattern_id == "oom"
    assert res.confidence == 0.91
    assert "JVM heap" in res.diagnosis
    assert res.fix_description == "Set -Xmx2g in JAVA_OPTS."

    call_args = client.post.call_args
    assert call_args.args[0].endswith("/chat/completions")
    assert call_args.kwargs["json"]["response_format"] == {"type": "json_object"}


def test_groq_timeout_fallback():
    cm, _ = _make_async_client_mock([httpx.TimeoutException("request timed out")])
    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", max_retries=1)
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})

    assert res.provider == "offline"
    assert res.fallback_used is True
    assert res.pattern_id == "oom"


def test_groq_rate_limit_429_fallback():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_429 = httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited", request=req)
    cm, _ = _make_async_client_mock([resp_429, resp_429])
    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", max_retries=2)
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})

    assert res.provider == "offline"
    assert res.fallback_used is True
    assert res.pattern_id == "oom"


def test_groq_http_500_fallback():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp_500 = httpx.Response(500, text="internal server error", request=req)
    cm, _ = _make_async_client_mock([resp_500])
    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", max_retries=1)
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})

    assert res.provider == "offline"
    assert res.fallback_used is True
    assert res.pattern_id == "oom"


def test_groq_invalid_json_fallback():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    payload = {"choices": [{"message": {"content": "NOT VALID JSON AT ALL"}}]}
    cm, _ = _make_async_client_mock([httpx.Response(200, json=payload, request=req)])
    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", max_retries=1)
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})

    assert res.provider == "offline"
    assert res.fallback_used is True
    assert res.pattern_id == "oom"


def test_groq_fallback_uses_raw_log_not_chunk_text():
    cm, _ = _make_async_client_mock([httpx.TimeoutException("timed out")])
    provider = GroqModelProvider(api_key="gsk_testmockkey1234567890", max_retries=1)
    chunks = [{"id": "acme-oom-001", "text": "OutOfMemoryError Java heap space runbook", "metadata": {"page": 1}, "score": 0.7}]
    with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "xyzzy unknown hardware cosmic ray", chunks, {})

    assert res.provider == "offline"
    assert res.fallback_used is True
    assert res.pattern_id == "unknown"


def test_ollama_diagnose_sync_live_path_qwen():
    payload = {
        "message": {
            "content": json.dumps({
                "diagnosis": "Container hit JVM heap limit.",
                "pattern_id": "oom",
                "confidence": 0.87,
                "fix_description": "Increase -Xmx to 2048m.",
                "citations": ["acme-oom-001"],
            })
        }
    }
    req = httpx.Request("POST", "http://localhost:11434/api/chat")
    cm, client = _make_async_client_mock([httpx.Response(200, json=payload, request=req)])

    provider = OllamaModelProvider(base_url="http://localhost:11434", model="qwen2.5:3b", max_retries=1)
    with patch("eka.providers.ollama.httpx.AsyncClient", return_value=cm):
        res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})

    assert res.provider == "ollama"
    assert res.model == "qwen2.5:3b"
    assert res.fallback_used is False
    assert res.pattern_id == "oom"
    assert res.confidence == 0.87

    call_args = client.post.call_args
    assert call_args.args[0] == "http://localhost:11434/api/chat"
    assert call_args.kwargs["json"]["model"] == "qwen2.5:3b"
    assert call_args.kwargs["json"]["format"] == "json"
    assert call_args.kwargs["json"]["stream"] is False


def test_reasoning_agent_calls_diagnose_sync():
    stub = MagicMock(spec=BaseModelProvider)
    stub.provider_name = "ollama"
    stub.analyze.side_effect = AssertionError("reasoning_agent must call diagnose_sync, not analyze")
    stub.diagnose_sync.return_value = LLMResponse(
        diagnosis="Stubbed live diagnosis",
        pattern_id="oom",
        confidence=0.86,
        fix_description="Raise heap limit",
        citations=["oom-1"],
        provider="ollama",
        model="qwen2.5:3b",
        fallback_used=False,
    )
    chunks = [{"id": "acme-oom-001", "text": "OOM runbook", "metadata": {"pdf_name": "runbook.pdf", "page": 12}, "score": 0.82}]
    state = {
        "tenant": "acme",
        "sanitized_log": "java.lang.OutOfMemoryError",
        "retrieved_chunks": chunks,
        "code_context": {"Dockerfile": "FROM openjdk:17"},
        "top_score": 0.82,
        "events": [],
    }

    with patch("eka.agents.get_llm", return_value=stub):
        out = reasoning_agent(state)

    stub.analyze.assert_not_called()
    stub.diagnose_sync.assert_called_once_with(
        "acme", "java.lang.OutOfMemoryError", chunks, {"Dockerfile": "FROM openjdk:17"}
    )
    assert out["llm_response"]["provider"] == "ollama"
    assert out["llm_response"]["model"] == "qwen2.5:3b"
    assert out["llm_response"]["fallback_used"] is False
    assert "Provider: ollama" in out["events"][-1]["detail"]


def test_groq_error_logging_redacts_api_key(caplog):
    fake_secret = "gsk_superSecretKeyValue1234567890"
    cm, _ = _make_async_client_mock([httpx.NetworkError(f"failed with key {fake_secret}")])
    provider = GroqModelProvider(api_key=fake_secret, max_retries=1)

    logger = logging.getLogger("eka.providers.groq")
    prev_disabled = logger.disabled
    logger.disabled = False
    try:
        with caplog.at_level(logging.WARNING, logger="eka.providers.groq"):
            with patch("eka.providers.groq.httpx.AsyncClient", return_value=cm):
                res = provider.diagnose_sync("acme", "java.lang.OutOfMemoryError", [], {})
    finally:
        logger.disabled = prev_disabled

    assert res.fallback_used is True
    assert fake_secret not in caplog.text
    assert "[REDACTED_GROQ_KEY]" in caplog.text

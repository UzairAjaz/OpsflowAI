from __future__ import annotations

import json
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from app.code_fix.context import CodeContext
from app.code_fix.llm import CodePatch, PatchGenerationError, generate_patch
from app.config import settings
from app.llm import StructuredLLM
from app.llm_guardrails import LLMGuardrailError
from app.state import Critique, Diagnosis, Remediation
from ingestion.severity import SeverityClassification


class FakeResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload: dict | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload or {}

    @property
    def text(self) -> str:
        return json.dumps(self._payload)

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("POST", "http://ollama.local/api/chat")
            response = httpx.Response(
                self.status_code,
                request=request,
                text=self.text,
            )
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=request,
                response=response,
            )


def _ollama_ok(content: str) -> FakeResponse:
    return FakeResponse(payload={"message": {"content": content}})


def _context() -> CodeContext:
    content = (
        "def divide(x):\n"
        "    return 1 / x\n"
        "\n"
        "def other():\n"
        "    return 2\n"
    )
    return CodeContext(
        file_path="app/sample.py",
        content=content,
        blob_sha="blob-sha",
        line=2,
        start_line=1,
        end_line=5,
        snippet="   1: def divide(x):\n   2:     return 1 / x",
    )


def _error() -> dict:
    return {
        "error_class": "ZeroDivisionError",
        "message": "division by zero",
        "environment": "staging",
        "commit_sha": "a" * 40,
        "stack_trace": 'File "/app/app/sample.py", line 2',
    }


def _valid_patch_dict() -> dict:
    return {
        "file_path": "app/sample.py",
        "unified_diff": "",
        "search": "    return 1 / x",
        "replace": "    return 0 if x == 0 else 1 / x",
        "explanation": "Avoid division by zero when x is zero.",
        "test_plan": ["cover x=0 and x!=0"],
    }


def _valid_patch_json() -> str:
    return json.dumps(_valid_patch_dict())


def main() -> None:
    originals = (
        settings.ollama_retry_attempts,
        settings.llm_max_retries,
        settings.llm_retry_base_delay_seconds,
        settings.llm_retry_max_delay_seconds,
        settings.llm_retry_backoff_multiplier,
    )
    settings.ollama_retry_attempts = 3
    settings.llm_max_retries = 2
    settings.llm_retry_base_delay_seconds = 1.0
    settings.llm_retry_max_delay_seconds = 8.0
    settings.llm_retry_backoff_multiplier = 2.0

    try:
        # --- Strict Pydantic models -------------------------------------
        model_patch = CodePatch.model_validate(_valid_patch_dict())
        assert model_patch.file_path == "app/sample.py"
        assert model_patch.search.startswith("    return"), "indentation was stripped"

        invalid_patch_payloads = [
            {**_valid_patch_dict(), "hallucinated": "field"},
            {k: v for k, v in _valid_patch_dict().items() if k != "explanation"},
            {**_valid_patch_dict(), "explanation": 123},
            {**_valid_patch_dict(), "search": "", "replace": ""},
            {**_valid_patch_dict(), "search": "only search", "replace": ""},
        ]
        for payload in invalid_patch_payloads:
            try:
                CodePatch.model_validate(payload)
            except ValidationError:
                pass
            else:
                raise AssertionError(f"CodePatch accepted invalid payload: {payload}")
        print("schema    -> strict CodePatch rejects extra, missing, and malformed fields")

        strict_model_cases = [
            (
                Diagnosis,
                {
                    "diagnosis": "x",
                    "root_cause": "y",
                    "severity": "high",
                    "evidence": ["e"],
                    "unexpected": "field",
                },
            ),
            (
                Diagnosis,
                {"diagnosis": "x", "root_cause": "y", "severity": "high", "evidence": "nope"},
            ),
            (
                Remediation,
                {"remediation_id": "x", "params": {"new_memory_limit": 2}, "rationale": "r"},
            ),
            (Critique, {"is_valid": True, "score": 101, "counterarguments": []}),
            (SeverityClassification, {"level": "CRITICAL", "reason": "x"}),
        ]
        for model, payload in strict_model_cases:
            try:
                model.model_validate(payload)
            except ValidationError:
                pass
            else:
                raise AssertionError(f"{model.__name__} accepted invalid payload: {payload}")
        print("schema    -> strict agent models reject extra/wrong-typed fields")

        # --- Retry on malformed output with correction prompt ------------
        calls: list[dict] = []
        responses = [
            _ollama_ok('{"file_path": "app/sample.py", broken'),
            _ollama_ok(_valid_patch_json()),
        ]

        def post_first(url, **kwargs):
            calls.append({"url": url, **kwargs})
            return responses.pop(0)

        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ) as sleep_mock:
            result = generate_patch(_context(), _error())

        assert result.file_path == "app/sample.py"
        assert "return 0 if x == 0 else 1 / x" in result.unified_diff
        assert result.unified_diff.startswith("--- a/app/sample.py")
        assert len(calls) == 2
        assert calls[0]["json"]["format"] == CodePatch.model_json_schema()
        correction = calls[1]["json"]["messages"][-1]["content"]
        assert "failed validation" in correction.lower()
        assert "validation errors" in correction.lower()
        assert "app/sample.py" in correction
        sleep_mock.assert_called_once_with(1.0)
        print("retry     -> malformed JSON retried with structured correction prompt")

        # --- Retry on hallucinated fields --------------------------------
        calls = []
        bad_extra = {**_valid_patch_dict(), "ghost_field": "value"}
        responses = [
            _ollama_ok(json.dumps(bad_extra)),
            _ollama_ok(_valid_patch_json()),
        ]
        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ):
            result = generate_patch(_context(), _error())
        assert len(calls) == 2
        correction = calls[1]["json"]["messages"][-1]["content"]
        assert "ghost_field" in correction
        assert result.search == "    return 1 / x"
        print("retry     -> hallucinated extra fields rejected and retried")

        # --- Retry on semantic file-path mismatch ------------------------
        calls = []
        wrong_path = {**_valid_patch_dict(), "file_path": "app/other.py"}
        responses = [
            _ollama_ok(json.dumps(wrong_path)),
            _ollama_ok(_valid_patch_json()),
        ]
        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ):
            result = generate_patch(_context(), _error())
        assert len(calls) == 2
        correction = calls[1]["json"]["messages"][-1]["content"]
        assert "app/other.py" in correction and "app/sample.py" in correction
        assert result.file_path == "app/sample.py"
        print("retry     -> semantic file_path mismatch rejected and retried")

        # --- Retry on search text that does not match --------------------
        calls = []
        missing_search = {**_valid_patch_dict(), "search": "    return 999"}
        responses = [
            _ollama_ok(json.dumps(missing_search)),
            _ollama_ok(_valid_patch_json()),
        ]
        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ):
            result = generate_patch(_context(), _error())
        assert len(calls) == 2
        correction = calls[1]["json"]["messages"][-1]["content"]
        assert "occur exactly once" in correction
        assert "return 0 if x == 0 else 1 / x" in result.unified_diff
        print("retry     -> invalid search block rejected and retried")

        # --- Ollama JSON schema format fallback to json mode -------------
        calls = []
        responses = [
            FakeResponse(status_code=400, payload={"error": "format schema unsupported"}),
            _ollama_ok(_valid_patch_json()),
        ]
        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ) as sleep_mock:
            result = generate_patch(_context(), _error())
        assert len(calls) == 2
        assert calls[0]["json"]["format"] == CodePatch.model_json_schema()
        assert calls[1]["json"]["format"] == "json"
        sleep_mock.assert_not_called()
        assert "return 0 if x == 0 else 1 / x" in result.unified_diff
        print("fallback  -> JSON schema format falls back to json mode safely")

        # --- Exhaust retries and fail safely -----------------------------
        calls = []
        responses = [
            _ollama_ok("{not valid"),
            _ollama_ok(json.dumps(bad_extra)),
            _ollama_ok('{"file_path": "app/sample.py"}'),
        ]
        with patch("app.code_fix.llm.httpx.post", side_effect=post_first), patch(
            "app.llm_guardrails.time.sleep"
        ) as sleep_mock:
            try:
                generate_patch(_context(), _error())
            except PatchGenerationError as exc:
                failure = exc
            else:
                raise AssertionError("generate_patch should fail after 3 attempts")
        assert len(calls) == 3
        assert failure.attempts == 3
        assert len(failure.failures) == 3
        assert failure.validation_errors
        assert [call.args[0] for call in sleep_mock.call_args_list] == [1.0, 2.0]
        print("failure   -> 3 total attempts then safe PatchGenerationError")

        # --- LangChain structured wrapper retry and validation -----------
        class FakeStructured:
            def __init__(self, sequence: list) -> None:
                self.sequence = list(sequence)
                self.calls: list[list] = []

            def invoke(self, messages, **kwargs):
                self.calls.append(list(messages))
                item = self.sequence.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item

        valid_diagnosis = {
            "diagnosis": "Division by zero",
            "root_cause": "x can be zero",
            "severity": "high",
            "evidence": ["return 1 / x"],
        }
        fake = FakeStructured(
            [{**valid_diagnosis, "extra_key": "boom"}, valid_diagnosis]
        )
        with patch("app.llm_guardrails.time.sleep") as sleep_mock:
            wrapper = StructuredLLM(Diagnosis, structured=fake)
            diagnosis = wrapper.invoke([("system", "prompt"), ("human", "log")])
        assert isinstance(diagnosis, Diagnosis)
        assert diagnosis.severity == "high"
        assert len(fake.calls) == 2
        correction = fake.calls[1][-1]["content"]
        assert "extra_key" in correction
        assert "Allowed JSON keys" in correction
        sleep_mock.assert_called_once_with(1.0)
        print("structured-> LangChain wrapper retries strict validation errors")

        # --- Structured wrapper exhausts retries -------------------------
        fake_fail = FakeStructured(
            [
                {**valid_diagnosis, "extra_key": "x"},
                {**valid_diagnosis, "severity": "catastrophic"},
                {**valid_diagnosis, "extra_key": "y"},
            ]
        )
        with patch("app.llm_guardrails.time.sleep"):
            wrapper = StructuredLLM(Diagnosis, structured=fake_fail)
            try:
                wrapper.invoke([("system", "prompt"), ("human", "log")])
            except LLMGuardrailError as exc:
                failure = exc
            else:
                raise AssertionError("StructuredLLM should fail after 3 attempts")
        assert len(fake_fail.calls) == 3
        assert failure.attempts == 3
        assert len(failure.failures) == 3
        print("structured-> wrapper exhausts 3 attempts and fails safely")

        print(
            "[ok] LLM guardrail checks passed "
            "(strict schemas, correction retries, backoff, JSON-schema fallback)"
        )
    finally:
        (
            settings.ollama_retry_attempts,
            settings.llm_max_retries,
            settings.llm_retry_base_delay_seconds,
            settings.llm_retry_max_delay_seconds,
            settings.llm_retry_backoff_multiplier,
        ) = originals


if __name__ == "__main__":
    main()

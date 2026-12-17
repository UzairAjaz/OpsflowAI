from __future__ import annotations

from typing import Any, Type, TypeVar

from langchain_ollama import ChatOllama
from pydantic import BaseModel

from app.config import settings
from app.llm_guardrails import (
    AttemptFailure,
    LLMGuardrailError,
    build_correction_prompt,
    build_schema_hint,
    parse_model_json,
    run_with_validation,
)
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span

T = TypeVar("T", bound=BaseModel)

log = get_logger(stage="llm.structured")


def get_llm(temperature: float | None = None) -> ChatOllama:
    return ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=settings.llm_temperature if temperature is None else temperature,
    )


class StructuredLLM:
    """Structured-output wrapper with strict validation and retry/backoff."""

    def __init__(
        self,
        schema: Type[T],
        temperature: float = 0.0,
        *,
        structured: Any | None = None,
    ) -> None:
        self.schema = schema
        self.temperature = temperature
        self._structured = structured

    def _get_structured(self) -> Any:
        if self._structured is None:
            llm = get_llm(temperature=self.temperature)
            self._structured = llm.with_structured_output(
                self.schema,
                method="json_schema",
            )
        return self._structured

    def _validate(self, raw: Any) -> T:
        if isinstance(raw, self.schema):
            return raw
        if isinstance(raw, str):
            return parse_model_json(self.schema, raw)
        if isinstance(raw, BaseModel):
            return self.schema.model_validate(raw.model_dump())
        if isinstance(raw, dict):
            return self.schema.model_validate(raw)
        return self.schema.model_validate(raw)

    def invoke(self, messages: Any, **kwargs: Any) -> T:
        base_messages = list(messages)
        schema = self.schema

        def invoke_structured(attempt: int, attempt_messages: list[dict[str, Any]]):
            structured = self._get_structured()
            if kwargs:
                return structured.invoke(attempt_messages, **kwargs)
            return structured.invoke(attempt_messages)

        def correction_builder(failure: AttemptFailure) -> str:
            return build_correction_prompt(
                errors=failure.validation_errors,
                error_message="" if failure.validation_errors else failure.message,
                schema_hint=build_schema_hint(schema),
                previous_output=failure.raw_output,
            )

        max_attempts = max(1, settings.llm_max_retries + 1)
        with span(
            "llm.structured",
            kind="internal",
            attributes={
                "llm.schema": schema.__name__,
                "llm.model": settings.ollama_model,
                "llm.max_attempts": max_attempts,
            },
        ) as active:
            try:
                result = run_with_validation(
                    invoke=invoke_structured,
                    validate=self._validate,
                    messages=base_messages,
                    max_attempts=max_attempts,
                    correction_builder=correction_builder,
                    base_delay_seconds=settings.llm_retry_base_delay_seconds,
                    max_delay_seconds=settings.llm_retry_max_delay_seconds,
                    multiplier=settings.llm_retry_backoff_multiplier,
                    on_failure=lambda failure, delay: set_span_attributes(
                        active,
                        {
                            "llm.failed_attempt": failure.attempt,
                            "llm.last_error_category": failure.category,
                        },
                    ),
                    log_fields={"schema": schema.__name__},
                )
            except LLMGuardrailError as exc:
                set_span_attributes(
                    active,
                    {
                        "llm.failed": True,
                        "llm.attempts": exc.attempts,
                    },
                )
                raise
            set_span_attributes(active, {"llm.failed": False})
            return result

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._get_structured(), name)


def get_structured_llm(schema: Type[T], temperature: float = 0.0) -> StructuredLLM:
    return StructuredLLM(schema, temperature=temperature)


__all__ = [
    "StructuredLLM",
    "get_llm",
    "get_structured_llm",
]

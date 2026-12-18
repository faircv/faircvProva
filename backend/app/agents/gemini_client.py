"""Client Gemini condiviso: output JSON validato con Pydantic e retry se non valido."""
import logging
import time
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from ..config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class GeminiError(RuntimeError):
    pass


_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        key = get_settings().gemini_api_key
        if not key:
            raise GeminiError("GEMINI_API_KEY mancante nel file .env")
        _client = genai.Client(api_key=key)
    return _client


def _config(system: str, schema: type[BaseModel], thinking: str | None) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=0.2,
        thinking_config=types.ThinkingConfig(thinking_level=thinking) if thinking else None,
    )


def generate_json(system: str, prompt: str, schema: type[T], retries: int = 1, fast: bool = False) -> T:
    """Chiede a Gemini una risposta conforme a `schema`; riprova fino a `retries` volte.

    fast=True usa GEMINI_FAST_MODEL (Flash-Lite): molto piu' rapido, adatto ai compiti semplici
    (anonimizzazione, domande del colloquio). Il ragionamento e' limitato da GEMINI_THINKING_LEVEL.
    """
    s = get_settings()
    model = s.gemini_fast_model if fast else s.gemini_model
    thinking: str | None = s.gemini_thinking_level or None
    last_err: Exception | None = None
    for attempt in range(1, retries + 2):
        t0 = time.perf_counter()
        try:
            try:
                resp = client().models.generate_content(model=model, contents=prompt, config=_config(system, schema, thinking))
            except genai_errors.ClientError as e:
                if thinking and "thinking" in str(e).lower():
                    # Il modello non accetta questo livello di ragionamento: riprovo con quello predefinito.
                    log.warning("%s non supporta thinking_level=%s, uso il predefinito", model, thinking)
                    thinking = None
                    resp = client().models.generate_content(model=model, contents=prompt, config=_config(system, schema, None))
                else:
                    raise
            log.info("Gemini %s -> %s in %.1fs", model, schema.__name__, time.perf_counter() - t0)
            return schema.model_validate_json(resp.text or "")
        except (ValidationError, ValueError) as e:
            log.warning("Risposta Gemini non valida (tentativo %s): %s", attempt, e)
            last_err = e
    raise GeminiError(f"Gemini non ha prodotto un JSON valido: {last_err}")

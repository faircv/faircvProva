"""Client Gemini condiviso: output JSON validato con Pydantic e retry se non valido."""
import logging
from typing import TypeVar

from google import genai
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


def generate_json(system: str, prompt: str, schema: type[T], retries: int = 2) -> T:
    """Chiede a Gemini una risposta conforme a `schema`; riprova fino a `retries` volte."""
    model = get_settings().gemini_model
    last_err: Exception | None = None
    for attempt in range(1, retries + 2):
        try:
            resp = client().models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_schema=schema,
                    temperature=0.2,
                ),
            )
            return schema.model_validate_json(resp.text or "")
        except (ValidationError, ValueError) as e:
            log.warning("Risposta Gemini non valida (tentativo %s): %s", attempt, e)
            last_err = e
    raise GeminiError(f"Gemini non ha prodotto un JSON valido: {last_err}")

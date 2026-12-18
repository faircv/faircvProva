"""Anonymizer a 3 livelli. Responsabile: Giuseppe.

Livello 1 (regex): e-mail, telefoni, URL, date di nascita, codice fiscale  -> FATTO (esempio)
Livello 2 (spaCy, modello it_core_news_sm): nomi di persona e luoghi       -> TODO
Livello 3 (Gemini): rifinitura di cio' che resta (genere, nazionalita'...)   -> TODO
"""
import re
from collections import Counter

from .contracts import AnonymizerInput, AnonymizerOutput, RemovedEntity

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("URL", re.compile(r"https?://\S+|www\.\S+|linkedin\.com/\S+", re.I)),
    ("PHONE", re.compile(r"(?:\+?\d{2,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}")),
    ("DATE_OF_BIRTH", re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}\b")),
    ("OTHER", re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b")),  # codice fiscale
]


class RegexSpacyLlmAnonymizer:
    def run(self, data: AnonymizerInput) -> AnonymizerOutput:
        text = data.raw_text
        removed: Counter[str] = Counter()
        for label, pattern in _PATTERNS:
            text, n = pattern.subn(f"[{label}]", text)
            removed[label] += n
        # TODO livello 2: spaCy -> sostituire entita' PER/LOC con [PERSON]/[ADDRESS]
        # TODO livello 3: Gemini -> rimuovere indizi residui (genere, eta', nazionalita', foto)
        return AnonymizerOutput(
            anonymized_text=text,
            removed=[RemovedEntity(type=k, count=v) for k, v in removed.items() if v],  # type: ignore[arg-type]
            levels_applied=["regex"],
        )

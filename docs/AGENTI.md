# Contratto degli agenti AI

Codice: `backend/app/agents/`. Ogni agente è una classe con un metodo `run(input) -> output`,
e input e output sono modelli Pydantic definiti in `agents/contracts.py`.

```
CV PDF --(PyMuPDF)--> testo --> Anonymizer --> Screener --+--> score < soglia: rejected, PDF cancellato, feedback
                                                           +--> score >= soglia: interview_pending --> Interviewer (chat WebSocket)
```

L'orchestratore (`agents/orchestrator.py`) parte in background dopo l'upload del CV.

## Anonymizer (Giuseppe)
- **Input** `AnonymizerInput { raw_text, keep_terms }` (`keep_terms` = requisiti dell'annuncio, che non vengono mai oscurati)
- **Output** `AnonymizerOutput { anonymized_text, removed: [{type, count}], levels_applied: ["regex","spacy","llm"] }`
- Sostituisce i dati personali con segnaposto: `[PERSON]`, `[EMAIL]`, `[PHONE]`, `[ADDRESS]`, `[DATE_OF_BIRTH]`, `[URL]`, `[OTHER]`.
- Livello 1, regex: e-mail, telefoni, URL, codice fiscale, date di nascita ed età.
- Livello 2, spaCy `it_core_news_sm`: persone (solo nome + cognome, per evitare falsi positivi come "Esperienza") e luoghi.
- Livello 3, Gemini: segnala gli indizi rimasti (genere, nazionalità, stato civile...). **Non riscrive il CV**: restituisce
  i frammenti esatti da oscurare e li sostituiamo noi, quindi il modello non può alterare o inventare contenuti.
- Se spaCy o la chiave Gemini mancano, il livello viene saltato e non compare in `levels_applied`.

## Screener (Santolo)
- **Input** `ScreenerInput { job: {title, description, requirements, nice_to_have}, anonymized_cv, threshold }`
- **Output** `ScreenerOutput { score 0-100, matched_requirements, missing_requirements, rationale, candidate_feedback }`
- La decisione pass/reject la prende l'orchestratore confrontando `score` con `screening_threshold` dell'annuncio.

## Interviewer (Santolo)
- **Input** `InterviewerInput { job, anonymized_cv, history: [{sender, content}], max_questions }`
- **Output** `InterviewerOutput { message, is_final, evaluation?: {score, strengths, weaknesses, summary} }`
- Una domanda per turno; dopo `max_questions` domande (default 5) chiude con `is_final=true` e la valutazione.

## Gemini
`agents/gemini_client.py` → `generate_json(system, prompt, Schema)`: chiede a Gemini un JSON conforme
allo schema Pydantic (structured output), lo valida e riprova fino a 2 volte se non è valido.
Modello configurabile con `GEMINI_MODEL` nel `.env` (default `gemini-3.8-flash`).

## Modalità senza chiave
Se `GEMINI_API_KEY` è vuota, `agents/registry.py` usa agenti finti (`agents/fakes.py`) con risposte
deterministiche marcate `[FAKE]`. Servono per i test e per far lavorare il frontend prima che gli agenti veri siano pronti.

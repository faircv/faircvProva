"""Orchestratore della pipeline: Anonymizer -> Screener -> (scarto | colloquio).

Viene lanciato in background dopo il caricamento del CV (POST /jobs/{id}/applications).
Responsabile: Santolo (logica agenti) con Giuseppe (cancellazione dati).
"""
import logging
import uuid

from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..models import (
    Application,
    ApplicationStatus,
    InterviewSession,
    ScreeningDecision,
    ScreeningResult,
)
from ..services import clock, email, pdf, storage
from . import registry
from .contracts import AnonymizerInput, JobContext, ScreenerInput

log = logging.getLogger(__name__)


def job_context(app: Application) -> JobContext:
    j = app.job
    return JobContext(title=j.title, description=j.description, requirements=j.requirements, nice_to_have=j.nice_to_have)


def purge_personal_data(db: Session, app: Application) -> None:
    """Cancella il PDF originale (i dati identificativi) di un candidato scartato."""
    if app.cv:
        app.cv.encrypted_pdf = None
        app.cv.purged_at = clock.now(db)
    app.data_purged_at = clock.now(db)


def process_application(application_id: uuid.UUID, db: Session | None = None) -> None:
    own_session = db is None
    db = db or SessionLocal()
    try:
        app = db.get(Application, application_id)
        if app is None or app.cv is None or app.cv.encrypted_pdf is None:
            return

        # 1. Anonymizer
        app.status = ApplicationStatus.anonymizing
        db.commit()
        raw = pdf.extract_text(storage.decrypt(app.cv.encrypted_pdf))
        anon = registry.anonymizer().run(AnonymizerInput(raw_text=raw))
        app.cv.anonymized_text = anon.anonymized_text
        app.cv.anonymization_report = anon.model_dump()

        # 2. Screener
        app.status = ApplicationStatus.screening
        db.commit()
        res = registry.screener().run(
            ScreenerInput(job=job_context(app), anonymized_cv=anon.anonymized_text, threshold=app.job.screening_threshold)
        )
        passed = res.score >= app.job.screening_threshold
        db.add(
            ScreeningResult(
                application_id=app.id,
                score=res.score,
                decision=ScreeningDecision.pass_ if passed else ScreeningDecision.reject,
                matched_requirements=res.matched_requirements,
                missing_requirements=res.missing_requirements,
                rationale=res.rationale,
                candidate_feedback=res.candidate_feedback,
                model_name=registry.model_name(),
            )
        )
        app.screening_score = res.score

        # 3. Esito dello screening
        if passed:
            app.status = ApplicationStatus.interview_pending
            db.add(InterviewSession(application_id=app.id))
            email.send(db, app.candidate_id, "interview_invite", f"Colloquio per {app.job.title}",
                       "La tua candidatura ha superato lo screening. Accedi a FairCV per il colloquio in chat.")
        else:
            app.status = ApplicationStatus.rejected
            purge_personal_data(db, app)
            email.send(db, app.candidate_id, "screening_rejected", f"Esito candidatura: {app.job.title}",
                       res.candidate_feedback)
        db.commit()
    except Exception as e:  # noqa: BLE001
        log.exception("Pipeline fallita per %s", application_id)
        db.rollback()
        app = db.get(Application, application_id)
        if app:
            app.status = ApplicationStatus.error
            app.error_detail = str(e)[:2000]
            db.commit()
    finally:
        if own_session:
            db.close()

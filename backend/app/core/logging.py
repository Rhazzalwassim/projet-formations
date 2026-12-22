"""Journalisation : chaque appel API est enregistré (utilisateur, endpoint, code HTTP, durée).
Aucun secret (mot de passe, jeton) n'est jamais enregistré."""
import logging
import time
import traceback
from datetime import datetime, timedelta, timezone
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

from fastapi import Request

from app.config import settings
from app.core.security import decoder_jeton
from app.database import SessionLocal
from app.erreurs import reponse_erreur
from app.models import Journal

DOSSIER_LOGS = Path(__file__).resolve().parents[2] / "logs"
DOSSIER_LOGS.mkdir(exist_ok=True)

logger = logging.getLogger("api")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    # Un fichier par jour, supprimé après la durée de conservation
    gestionnaire = TimedRotatingFileHandler(
        DOSSIER_LOGS / "api.log", when="midnight", backupCount=settings.CONSERVATION_JOURNAUX_JOURS, encoding="utf-8",
    )
    gestionnaire.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(gestionnaire)


def purger_journaux(jours: int = settings.CONSERVATION_JOURNAUX_JOURS) -> int:
    """Supprime de la base les journaux plus anciens que la durée de conservation."""
    limite = datetime.now(timezone.utc) - timedelta(days=jours)
    with SessionLocal() as db:
        nombre = db.query(Journal).filter(Journal.date < limite).delete()
        db.commit()
    return nombre


async def middleware_journal(request: Request, call_next):
    debut = time.perf_counter()
    try:
        reponse = await call_next(request)
    except Exception as exc:
        # Type et emplacement seulement : le message pourrait contenir des données de l'utilisateur
        logger.error("Erreur interne %s\n%s", type(exc).__name__, "".join(traceback.format_tb(exc.__traceback__)))
        reponse = reponse_erreur(500, "Erreur interne : réessayez plus tard")
    duree_ms = round((time.perf_counter() - debut) * 1000, 2)

    if request.url.path.startswith("/api/"):
        utilisateur_id = None
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            donnees = decoder_jeton(auth[7:])
            if donnees and "sub" in donnees:
                utilisateur_id = int(donnees["sub"])
        logger.info(
            "user=%s %s %s -> %s (%.1f ms)",
            utilisateur_id, request.method, request.url.path, reponse.status_code, duree_ms,
        )
        db = SessionLocal()
        try:
            db.add(Journal(
                utilisateur_id=utilisateur_id, methode=request.method, endpoint=request.url.path[:255],
                code_http=reponse.status_code, duree_ms=duree_ms,
            ))
            db.commit()
        except Exception:  # la journalisation ne doit jamais faire échouer la requête
            db.rollback()
        finally:
            db.close()

    reponse.headers["X-Temps-Reponse-ms"] = str(duree_ms)
    return reponse

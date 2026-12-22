"""Paramètres du service, modifiables par l'administrateur et conservés en base."""
from limits import parse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Parametre
from app.schemas import Parametres


def _quota_par_defaut() -> int:
    limite = parse(settings.RATE_LIMIT_RECO)
    return max(1, round(limite.amount * 60 / limite.get_expiry()))


def lire_parametres(db: Session) -> Parametres:
    valeurs = {"seuil_similarite": settings.SEUIL_SIMILARITE, "quota_recommandations_par_minute": _quota_par_defaut()}
    valeurs.update({p.cle: p.valeur for p in db.query(Parametre).all() if p.cle in Parametres.model_fields})
    return Parametres(**valeurs)


def enregistrer_parametres(db: Session, parametres: Parametres) -> Parametres:
    for cle, valeur in parametres.model_dump().items():
        db.merge(Parametre(cle=cle, valeur=valeur))
    db.commit()
    return lire_parametres(db)


def limite_recommandations() -> str:
    """Limite appliquée à chaque appel : un changement de l'administrateur est immédiat."""
    with SessionLocal() as db:
        return f"{lire_parametres(db).quota_recommandations_par_minute}/minute"

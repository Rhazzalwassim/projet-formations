import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import exiger_roles, utilisateur_courant
from app.database import get_db
from app.limiter import limiter
from app.models import Feedback, Formation, Profil, Recommandation, RecommandationItem, Utilisateur
from app.schemas import (
    FeedbackIn, FeedbackOut, FormationOut, ItemOut, RecommandationIn, RecommandationOut, RecommandationResume,
)
from app.services.recommender import FormationDonnee, MoteurRecommandation, ProfilDonnee

router = APIRouter(prefix="/api/v1", tags=["Recommandations"])
moteur = MoteurRecommandation(moteur=settings.MOTEUR, seuil=settings.SEUIL_SIMILARITE)


def _vers_donnee(f: Formation) -> FormationDonnee:
    return FormationDonnee(
        id=f.id, titre=f.titre, description=f.description, prerequis=f.prerequis or [],
        competences=f.competences or [], niveau=f.niveau, duree_heures=f.duree_heures,
        domaine=f.domaine, modalite=f.modalite,
    )


def _serialiser(reco: Recommandation, competences_inconnues: list[str] | None = None) -> RecommandationOut:
    return RecommandationOut(
        id=reco.id, cree_le=reco.cree_le, mode=reco.mode, message=reco.message, duree_ms=reco.duree_ms,
        competences_inconnues=competences_inconnues if competences_inconnues is not None
        else reco.profil_snapshot.get("_competences_inconnues", []),
        items=[
            ItemOut(
                rang=i.rang, score=round(i.score, 4), pourcentage=round(i.score * 100),
                formation=FormationOut.model_validate(i.formation), explication=i.explication,
            )
            for i in reco.items
        ],
    )


@router.post("/recommandations", response_model=RecommandationOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_RECO)
def generer(
    request: Request, parametres: RecommandationIn,
    utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db),
):
    """Génère un classement de formations pour le profil de l'étudiant connecté (appels limités)."""
    debut = time.perf_counter()
    profil = db.query(Profil).filter_by(utilisateur_id=utilisateur.id).first()
    if not profil:
        raise HTTPException(status_code=404, detail="Profil non trouvé : créez votre profil avant de demander des recommandations")

    requete = db.query(Formation).filter(Formation.active.is_(True))
    if db.query(Formation).filter(Formation.active.is_(True)).count() == 0:
        raise HTTPException(status_code=404, detail="Le catalogue est vide : aucune formation disponible")
    if parametres.domaine:
        requete = requete.filter(func.lower(Formation.domaine) == parametres.domaine.strip().lower())
    if parametres.modalite:
        requete = requete.filter(Formation.modalite == parametres.modalite)
    formations = requete.all()

    feedbacks = {fb.formation_id: fb.type for fb in db.query(Feedback).filter_by(utilisateur_id=utilisateur.id)}
    popularite = dict(
        db.query(Feedback.formation_id, func.count()).filter(Feedback.type == "utile").group_by(Feedback.formation_id).all()
    )
    donnees_profil = ProfilDonnee(
        niveau=profil.niveau, competences=profil.competences or [], interets=profil.interets or [],
        objectifs=profil.objectifs or "", disponibilite=profil.disponibilite or 0,
    )
    resultat = moteur.recommander(
        donnees_profil, [_vers_donnee(f) for f in formations], k=parametres.k,
        feedbacks=feedbacks, popularite=popularite,
    )

    snapshot = {
        "niveau": profil.niveau, "competences": profil.competences, "interets": profil.interets,
        "objectifs": profil.objectifs, "disponibilite": profil.disponibilite,
        "parametres": parametres.model_dump(), "_competences_inconnues": resultat.competences_inconnues,
    }
    reco = Recommandation(utilisateur_id=utilisateur.id, profil_snapshot=snapshot, mode=resultat.mode, message=resultat.message)
    for rang, item in enumerate(resultat.items, start=1):
        reco.items.append(RecommandationItem(formation_id=item.formation.id, rang=rang, score=item.score, explication=item.explication))
    reco.duree_ms = round((time.perf_counter() - debut) * 1000, 2)
    db.add(reco)
    db.commit()
    db.refresh(reco)
    return _serialiser(reco, resultat.competences_inconnues)


@router.get("/recommandations", response_model=list[RecommandationResume])
def historique(utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    """Historique des recommandations de l'utilisateur connecté."""
    recos = db.query(Recommandation).filter_by(utilisateur_id=utilisateur.id).order_by(Recommandation.cree_le.desc()).all()
    return [RecommandationResume(id=r.id, cree_le=r.cree_le, mode=r.mode, nb_items=len(r.items), consultee=r.consultee) for r in recos]


@router.get("/recommandations/{reco_id}", response_model=RecommandationOut)
def consulter(reco_id: int, utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    """Consulte une recommandation et ses explications (propriétaire ou administrateur)."""
    reco = db.get(Recommandation, reco_id)
    if not reco:
        raise HTTPException(status_code=404, detail="Recommandation introuvable")
    if reco.utilisateur_id != utilisateur.id and utilisateur.role != "admin":
        raise HTTPException(status_code=403, detail="Accès interdit à la recommandation d'un autre utilisateur")
    if reco.utilisateur_id == utilisateur.id and not reco.consultee:
        reco.consultee = True
        db.commit()
        db.refresh(reco)
    return _serialiser(reco)


@router.post("/feedback", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def donner_feedback(donnees: FeedbackIn, utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db)):
    """Enregistre « utile », « non_pertinent » ou « deja_suivi » ; un nouveau vote remplace l'ancien."""
    reco = db.get(Recommandation, donnees.recommandation_id)
    if not reco:
        raise HTTPException(status_code=404, detail="Recommandation introuvable")
    if reco.utilisateur_id != utilisateur.id:
        raise HTTPException(status_code=403, detail="Cette recommandation ne vous appartient pas")
    if donnees.formation_id not in {i.formation_id for i in reco.items}:
        raise HTTPException(status_code=422, detail="Cette formation ne fait pas partie de la recommandation")

    feedback = db.query(Feedback).filter_by(utilisateur_id=utilisateur.id, formation_id=donnees.formation_id).first()
    if feedback:
        feedback.type = donnees.type
        feedback.recommandation_id = donnees.recommandation_id
    else:
        feedback = Feedback(utilisateur_id=utilisateur.id, **donnees.model_dump())
        db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return feedback

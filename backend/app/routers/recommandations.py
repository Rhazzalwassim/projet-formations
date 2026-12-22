import math
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import exiger_roles, utilisateur_courant
from app.database import get_db
from app.limiter import limiter
from app.models import Feedback, Formation, Profil, Recommandation, RecommandationItem, Selection, Utilisateur
from app.schemas import (
    EtapeOut, FeedbackDetail, FeedbackIn, FeedbackOut, FormationOut, ItemOut, ParcoursOut, RecommandationIn, RecommandationOut, RecommandationResume, Reponse, TypeFeedback, ok,
)
from app.services.collaboratif import VALEUR_SELECTION, VALEURS, affinites
from app.services.parametres import limite_recommandations, lire_parametres
from app.services.parcours import construire_parcours, prerequis_manquants
from app.services.recommender import (
    POIDS, FormationDonnee, MoteurRecommandation, ProfilDonnee, Resultat, normaliser,
)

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


def _profil_ou_404(db: Session, utilisateur: Utilisateur) -> Profil:
    profil = db.query(Profil).filter_by(utilisateur_id=utilisateur.id).first()
    if not profil:
        raise HTTPException(status_code=404, detail="Profil non trouvé : créez votre profil avant de demander des recommandations")
    return profil


def _interactions(db: Session) -> dict[int, dict[int, float]]:
    """Avis et sélections de tous les étudiants ; un avis explicite l'emporte sur une sélection."""
    interactions: dict[int, dict[int, float]] = {}
    for uid, fid in db.query(Selection.utilisateur_id, Selection.formation_id):
        interactions.setdefault(uid, {})[fid] = VALEUR_SELECTION
    for uid, fid, type_ in db.query(Feedback.utilisateur_id, Feedback.formation_id, Feedback.type):
        interactions.setdefault(uid, {})[fid] = VALEURS[type_]
    return interactions


def _competences_acquises(db: Session, utilisateur: Utilisateur) -> set[str]:
    """Compétences des formations que l'étudiant a déclarées « déjà suivies »."""
    suivies = db.query(Formation).join(Feedback, Feedback.formation_id == Formation.id).filter(
        Feedback.utilisateur_id == utilisateur.id, Feedback.type == "deja_suivi")
    return {normaliser(c) for f in suivies for c in f.competences or []}


def _classer(db: Session, utilisateur: Utilisateur, profil: Profil, formations: list[FormationDonnee], k: int,
             seuil: float | None = None) -> Resultat:
    """Classement hybride : contenu, règles métier, feedback de l'étudiant et choix d'étudiants proches."""
    feedbacks = {fb.formation_id: fb.type for fb in db.query(Feedback).filter_by(utilisateur_id=utilisateur.id)}
    popularite = dict(
        db.query(Feedback.formation_id, func.count()).filter(Feedback.type == "utile").group_by(Feedback.formation_id).all()
    )
    reglages = lire_parametres(db)
    return moteur.recommander(
        ProfilDonnee(
            niveau=profil.niveau, competences=profil.competences or [], interets=profil.interets or [],
            objectifs=profil.objectifs or "", disponibilite=profil.disponibilite or 0,
        ),
        formations, k=k, feedbacks=feedbacks, popularite=popularite,
        seuil=reglages.seuil_similarite if seuil is None else seuil,
        poids={c: getattr(reglages, f"poids_{c}") for c in POIDS},
        acquises=_competences_acquises(db, utilisateur), affinites=affinites(utilisateur.id, _interactions(db)),
    )


@router.post("/recommandations", response_model=Reponse[RecommandationOut], status_code=status.HTTP_201_CREATED)
@limiter.limit(limite_recommandations)
def generer(
    request: Request, parametres: RecommandationIn,
    utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db),
):
    """Génère un classement de formations pour le profil de l'étudiant connecté (appels limités)."""
    debut = time.perf_counter()
    profil = _profil_ou_404(db, utilisateur)

    requete = db.query(Formation).filter(Formation.active.is_(True))
    if db.query(Formation).filter(Formation.active.is_(True)).count() == 0:
        raise HTTPException(status_code=404, detail="Le catalogue est vide : aucune formation disponible")
    if parametres.domaine:
        requete = requete.filter(func.lower(Formation.domaine) == parametres.domaine.strip().lower())
    if parametres.modalite:
        requete = requete.filter(Formation.modalite == parametres.modalite)
    resultat = _classer(db, utilisateur, profil, [_vers_donnee(f) for f in requete.all()], k=parametres.k)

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
    return ok(_serialiser(reco, resultat.competences_inconnues), "Recommandations générées")


@router.get("/recommandations", response_model=Reponse[list[RecommandationResume]])
def historique(utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    """Historique des recommandations de l'utilisateur connecté."""
    recos = db.query(Recommandation).filter_by(utilisateur_id=utilisateur.id).order_by(Recommandation.cree_le.desc()).all()
    return ok([RecommandationResume(id=r.id, cree_le=r.cree_le, mode=r.mode, nb_items=len(r.items), consultee=r.consultee) for r in recos])


@router.get("/recommandations/{reco_id}", response_model=Reponse[RecommandationOut])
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
    return ok(_serialiser(reco))


@router.post("/feedback", response_model=Reponse[FeedbackOut], status_code=status.HTTP_201_CREATED)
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
    return ok(feedback, "Avis enregistré")


@router.get("/feedback", response_model=Reponse[list[FeedbackDetail]])
def mes_avis(type: TypeFeedback | None = None, utilisateur: Utilisateur = Depends(exiger_roles("etudiant")),
             db: Session = Depends(get_db)):
    """Avis de l'étudiant connecté ; `type=deja_suivi` donne ses formations suivies."""
    requete = db.query(Feedback).filter_by(utilisateur_id=utilisateur.id)
    if type:
        requete = requete.filter_by(type=type)
    return ok(requete.order_by(Feedback.cree_le.desc()).all())


@router.delete("/feedback/{feedback_id}", status_code=status.HTTP_204_NO_CONTENT)
def annuler_avis(feedback_id: int, utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db)):
    """Annule un avis : la formation est de nouveau classée normalement."""
    feedback = db.get(Feedback, feedback_id)
    if not feedback:
        raise HTTPException(status_code=404, detail="Avis introuvable")
    if feedback.utilisateur_id != utilisateur.id:
        raise HTTPException(status_code=403, detail="Cet avis ne vous appartient pas")
    db.delete(feedback)
    db.commit()


@router.get("/parcours", response_model=Reponse[ParcoursOut])
@limiter.limit(limite_recommandations)
def parcours(request: Request, formation_id: int | None = Query(None, gt=0, description="Formation visée ; vide = choix automatique"),
             utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db)):
    """Propose un parcours de plusieurs cours, ordonnés selon les prérequis, jusqu'à une formation visée."""
    profil = _profil_ou_404(db, utilisateur)
    formations = {f.id: f for f in db.query(Formation).filter(Formation.active.is_(True))}
    if not formations:
        raise HTTPException(status_code=404, detail="Le catalogue est vide : aucune formation disponible")
    if formation_id and formation_id not in formations:
        raise HTTPException(status_code=404, detail="Formation introuvable")

    donnees = {i: _vers_donnee(f) for i, f in formations.items()}
    acquises = _competences_acquises(db, utilisateur) | {normaliser(c) for c in profil.competences or []}
    if formation_id:
        objectif = donnees[formation_id]
    else:
        # Meilleure recommandation qui demande une préparation ; à défaut, la première du classement
        meilleures = [i.formation for i in _classer(db, utilisateur, profil, list(donnees.values()), k=10).items]
        if not meilleures:
            raise HTTPException(status_code=404, detail="Aucune formation ne correspond à votre profil : choisissez une formation visée")
        objectif = next((f for f in meilleures if prerequis_manquants(f, acquises)), meilleures[0])

    classement = _classer(db, utilisateur, profil, list(donnees.values()), k=len(donnees), seuil=0)
    resultat = construire_parcours(objectif, list(donnees.values()), acquises,
                                   {i.formation.id: i.score for i in classement.items})
    duree = sum(e.formation.duree_heures for e in resultat.etapes)
    nombre = len(resultat.etapes)
    return ok(
        ParcoursOut(
            objectif=FormationOut.model_validate(formations[objectif.id]),
            etapes=[
                EtapeOut(ordre=n, formation=FormationOut.model_validate(formations[e.formation.id]), prepare=e.prepare,
                         objectif=e.formation.id == objectif.id)
                for n, e in enumerate(resultat.etapes, start=1)
            ],
            duree_totale_heures=duree,
            semaines_estimees=math.ceil(duree / profil.disponibilite) if profil.disponibilite else None,
            prerequis_non_couverts=resultat.prerequis_non_couverts,
        ),
        f"Parcours de {nombre} formations" if nombre > 1 else "Aucune préparation à ajouter pour cette formation",
    )

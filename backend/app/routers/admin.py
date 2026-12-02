from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import exiger_roles, hacher_mot_de_passe
from app.database import get_db
from app.models import Feedback, Formation, Journal, Recommandation, RecommandationItem, Selection, Utilisateur
from app.schemas import UtilisateurAdminIn, UtilisateurOut, UtilisateurPatch

router = APIRouter(prefix="/api/v1", tags=["Administration et statistiques"])
admin = exiger_roles("admin")


@router.get("/statistiques")
def statistiques(_: Utilisateur = Depends(exiger_roles("admin", "gestionnaire")), db: Session = Depends(get_db)):
    """Indicateurs d'usage du service de recommandation."""
    fb = dict(db.query(Feedback.type, func.count()).group_by(Feedback.type).all())
    total_fb = sum(fb.values())
    top_reco = (
        db.query(Formation.titre, func.count(RecommandationItem.id).label("n"))
        .join(RecommandationItem, RecommandationItem.formation_id == Formation.id)
        .group_by(Formation.id).order_by(func.count(RecommandationItem.id).desc()).limit(5).all()
    )
    top_sel = (
        db.query(Formation.titre, func.count(Selection.id))
        .join(Selection, Selection.formation_id == Formation.id)
        .group_by(Formation.id).order_by(func.count(Selection.id).desc()).limit(5).all()
    )
    par_domaine = db.query(Formation.domaine, func.count()).filter(Formation.active.is_(True)).group_by(Formation.domaine).all()
    nb_reco = db.query(Recommandation).count()
    return {
        "utilisateurs": dict(db.query(Utilisateur.role, func.count()).group_by(Utilisateur.role).all()),
        "formations_actives": db.query(Formation).filter(Formation.active.is_(True)).count(),
        "formations_par_domaine": {d: n for d, n in par_domaine},
        "recommandations": nb_reco,
        "recommandations_consultees": db.query(Recommandation).filter(Recommandation.consultee.is_(True)).count(),
        "recommandations_mode_repli": db.query(Recommandation).filter_by(mode="repli").count(),
        "temps_moyen_generation_ms": round(db.query(func.avg(Recommandation.duree_ms)).scalar() or 0, 2),
        "feedbacks": {"utile": fb.get("utile", 0), "non_pertinent": fb.get("non_pertinent", 0), "deja_suivi": fb.get("deja_suivi", 0)},
        "taux_utile": round(fb.get("utile", 0) / total_fb, 3) if total_fb else None,
        "selections": db.query(Selection).count(),
        "top_formations_recommandees": [{"titre": t, "nombre": n} for t, n in top_reco],
        "top_formations_selectionnees": [{"titre": t, "nombre": n} for t, n in top_sel],
        "appels_api": db.query(Journal).count(),
        "erreurs_api": db.query(Journal).filter(Journal.code_http >= 400).count(),
    }


@router.get("/admin/utilisateurs", response_model=list[UtilisateurOut])
def lister_utilisateurs(_: Utilisateur = Depends(admin), db: Session = Depends(get_db)):
    return db.query(Utilisateur).order_by(Utilisateur.id).all()


@router.post("/admin/utilisateurs", response_model=UtilisateurOut, status_code=status.HTTP_201_CREATED)
def creer_utilisateur(donnees: UtilisateurAdminIn, _: Utilisateur = Depends(admin), db: Session = Depends(get_db)):
    """L'administrateur peut créer des comptes gestionnaire ou admin."""
    if db.query(Utilisateur).filter_by(email=donnees.email.lower()).first():
        raise HTTPException(status_code=409, detail="Un compte existe déjà avec cet e-mail")
    u = Utilisateur(email=donnees.email.lower(), nom=donnees.nom, role=donnees.role, mot_de_passe_hash=hacher_mot_de_passe(donnees.password))
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@router.patch("/admin/utilisateurs/{utilisateur_id}", response_model=UtilisateurOut)
def modifier_utilisateur(utilisateur_id: int, donnees: UtilisateurPatch, courant: Utilisateur = Depends(admin), db: Session = Depends(get_db)):
    u = db.get(Utilisateur, utilisateur_id)
    if not u:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if u.id == courant.id and (donnees.actif is False or (donnees.role and donnees.role != "admin")):
        raise HTTPException(status_code=400, detail="Vous ne pouvez pas désactiver ou rétrograder votre propre compte")
    if donnees.role is not None:
        u.role = donnees.role
    if donnees.actif is not None:
        u.actif = donnees.actif
    db.commit()
    db.refresh(u)
    return u


@router.get("/admin/journaux")
def journaux(limite: int = 100, _: Utilisateur = Depends(admin), db: Session = Depends(get_db)):
    lignes = db.query(Journal).order_by(Journal.id.desc()).limit(min(limite, 1000)).all()
    return [
        {"date": j.date, "utilisateur_id": j.utilisateur_id, "methode": j.methode, "endpoint": j.endpoint,
         "code_http": j.code_http, "duree_ms": j.duree_ms}
        for j in lignes
    ]

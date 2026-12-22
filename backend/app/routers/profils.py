from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.security import exiger_roles, utilisateur_courant
from app.database import get_db
from app.models import Profil, Utilisateur
from app.schemas import ProfilIn, ProfilOut, Reponse, ok

router = APIRouter(prefix="/api/v1/profils", tags=["Profils"])


@router.post("", response_model=Reponse[ProfilOut], status_code=status.HTTP_201_CREATED)
def creer_ou_mettre_a_jour(
    donnees: ProfilIn, response: Response,
    utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db),
):
    """Crée le profil de l'étudiant connecté (201) ou le met à jour s'il existe (200)."""
    profil = db.query(Profil).filter_by(utilisateur_id=utilisateur.id).first()
    if profil:
        for cle, valeur in donnees.model_dump().items():
            setattr(profil, cle, valeur)
        response.status_code = status.HTTP_200_OK
    else:
        profil = Profil(utilisateur_id=utilisateur.id, **donnees.model_dump())
        db.add(profil)
    db.commit()
    db.refresh(profil)
    return ok(profil, "Profil enregistré")


@router.get("/me", response_model=Reponse[ProfilOut])
def mon_profil(utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    profil = db.query(Profil).filter_by(utilisateur_id=utilisateur.id).first()
    if not profil:
        raise HTTPException(status_code=404, detail="Profil non trouvé : créez votre profil")
    return ok(profil)


@router.get("/{profil_id}", response_model=Reponse[ProfilOut])
def lire_profil(profil_id: int, utilisateur: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    """Un étudiant ne peut consulter que **son propre** profil ; l'administrateur voit tout."""
    profil = db.get(Profil, profil_id)
    if not profil:
        raise HTTPException(status_code=404, detail="Profil introuvable")
    if profil.utilisateur_id != utilisateur.id and utilisateur.role != "admin":
        raise HTTPException(status_code=403, detail="Accès interdit au profil d'un autre utilisateur")
    return ok(profil)

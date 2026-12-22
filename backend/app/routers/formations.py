from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import exiger_roles, utilisateur_courant
from app.database import get_db
from app.limiter import limiter
from app.models import Formation, Selection, Utilisateur
from app.schemas import FormationIn, FormationOut, Modalite, Niveau, PageFormations, RapportImport, Reponse, SelectionIn, SelectionOut, ok
from app.services.catalogue import ErreurCSV, enregistrer, importer_formations

router = APIRouter(prefix="/api/v1", tags=["Catalogue"])
gestion = exiger_roles("gestionnaire", "admin")


@router.get("/formations", response_model=Reponse[PageFormations])
def lister(
    domaine: str | None = None,
    niveau: Niveau | None = None,
    modalite: Modalite | None = None,
    duree_max: int | None = Query(None, gt=0),
    q: str | None = Query(None, max_length=100, description="Recherche dans le titre et la description"),
    page: int = Query(1, ge=1),
    taille: int = Query(20, ge=1, le=100),
    _: Utilisateur = Depends(utilisateur_courant),
    db: Session = Depends(get_db),
):
    requete = db.query(Formation).filter(Formation.active.is_(True))
    if domaine:
        requete = requete.filter(func.lower(Formation.domaine) == domaine.strip().lower())
    if niveau:
        requete = requete.filter(Formation.niveau == niveau)
    if modalite:
        requete = requete.filter(Formation.modalite == modalite)
    if duree_max:
        requete = requete.filter(Formation.duree_heures <= duree_max)
    if q:
        motif = f"%{q.strip().lower()}%"
        requete = requete.filter(func.lower(Formation.titre).like(motif) | func.lower(Formation.description).like(motif))
    total = requete.count()
    items = requete.order_by(Formation.titre).offset((page - 1) * taille).limit(taille).all()
    return ok({"total": total, "page": page, "taille": taille, "items": items}, f"{total} formation(s)")


@router.get("/formations/domaines", response_model=Reponse[list[str]])
def domaines(_: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    lignes = db.query(Formation.domaine).filter(Formation.active.is_(True)).distinct().order_by(Formation.domaine)
    return ok([d for (d,) in lignes])


@router.get("/formations/{formation_id}", response_model=Reponse[FormationOut])
def lire(formation_id: int, _: Utilisateur = Depends(utilisateur_courant), db: Session = Depends(get_db)):
    formation = db.get(Formation, formation_id)
    if not formation or not formation.active:
        raise HTTPException(status_code=404, detail="Formation introuvable")
    return ok(formation)


@router.post("/formations", response_model=Reponse[FormationOut], status_code=status.HTTP_201_CREATED)
def creer(donnees: FormationIn, _: Utilisateur = Depends(gestion), db: Session = Depends(get_db)):
    ancienne = db.query(Formation).filter(func.lower(Formation.titre) == donnees.titre.lower()).first()
    if ancienne and ancienne.active:
        raise HTTPException(status_code=409, detail="Une formation porte déjà ce titre")
    formation = enregistrer(db, donnees, ancienne)
    db.commit()
    db.refresh(formation)
    return ok(formation, "Formation ajoutée")


@router.put("/formations/{formation_id}", response_model=Reponse[FormationOut])
def modifier(formation_id: int, donnees: FormationIn, _: Utilisateur = Depends(gestion), db: Session = Depends(get_db)):
    formation = db.get(Formation, formation_id)
    if not formation or not formation.active:
        raise HTTPException(status_code=404, detail="Formation introuvable")
    doublon = db.query(Formation).filter(func.lower(Formation.titre) == donnees.titre.lower(), Formation.id != formation_id).first()
    if doublon:
        raise HTTPException(status_code=409, detail="Une autre formation porte déjà ce titre")
    for cle, valeur in donnees.model_dump().items():
        setattr(formation, cle, valeur)
    db.commit()
    db.refresh(formation)
    return ok(formation, "Formation mise à jour")


@router.delete("/formations/{formation_id}", status_code=status.HTTP_204_NO_CONTENT)
def supprimer(formation_id: int, _: Utilisateur = Depends(gestion), db: Session = Depends(get_db)):
    """Suppression logique : la formation est désactivée (l'historique reste cohérent)."""
    formation = db.get(Formation, formation_id)
    if not formation or not formation.active:
        raise HTTPException(status_code=404, detail="Formation introuvable")
    formation.active = False
    db.commit()


@router.post("/formations/import", response_model=Reponse[RapportImport])
@limiter.limit(settings.RATE_LIMIT_IMPORT)
async def importer(request: Request, fichier: UploadFile = File(...), _: Utilisateur = Depends(gestion), db: Session = Depends(get_db)):
    """Importe un catalogue CSV et renvoie un rapport de qualité (lignes importées / rejetées)."""
    if not (fichier.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Seuls les fichiers .csv sont acceptés")
    contenu = await fichier.read(settings.TAILLE_MAX_CSV_KO * 1024 + 1)
    if len(contenu) > settings.TAILLE_MAX_CSV_KO * 1024:
        raise HTTPException(status_code=413, detail=f"Fichier trop volumineux (max {settings.TAILLE_MAX_CSV_KO} Ko)")
    try:
        return ok(importer_formations(db, contenu), "Import terminé")
    except ErreurCSV as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ---------- Sélections (formations choisies par l'étudiant) ----------
@router.post("/selections", response_model=Reponse[SelectionOut], status_code=status.HTTP_201_CREATED)
def selectionner(donnees: SelectionIn, utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db)):
    formation = db.get(Formation, donnees.formation_id)
    if not formation or not formation.active:
        raise HTTPException(status_code=404, detail="Formation introuvable")
    if db.query(Selection).filter_by(utilisateur_id=utilisateur.id, formation_id=formation.id).first():
        raise HTTPException(status_code=409, detail="Formation déjà sélectionnée")
    selection = Selection(utilisateur_id=utilisateur.id, formation_id=formation.id)
    db.add(selection)
    db.commit()
    db.refresh(selection)
    return ok(selection, "Formation sélectionnée")


@router.get("/selections", response_model=Reponse[list[SelectionOut]])
def mes_selections(utilisateur: Utilisateur = Depends(exiger_roles("etudiant")), db: Session = Depends(get_db)):
    return ok(db.query(Selection).filter_by(utilisateur_id=utilisateur.id).order_by(Selection.cree_le.desc()).all())

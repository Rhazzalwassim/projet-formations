"""Import d'un catalogue CSV avec contrôle de la qualité des données.

Format attendu (séparateur « , » ou « ; », encodage UTF-8) :
titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite
Les listes (prerequis, competences) sont séparées par « | ».
"""
import csv
import io

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models import Formation
from app.schemas import FormationIn

COLONNES = ["titre", "description", "prerequis", "competences", "niveau", "duree_heures", "domaine", "modalite"]


class ErreurCSV(ValueError):
    pass


def _liste(valeur: str) -> list[str]:
    return [v.strip() for v in (valeur or "").split("|") if v.strip()]


def lire_csv(contenu: bytes) -> list[dict]:
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ErreurCSV("Le fichier doit être encodé en UTF-8") from e
    if not texte.strip():
        raise ErreurCSV("Le fichier est vide")
    try:
        dialecte = csv.Sniffer().sniff(texte.splitlines()[0], delimiters=",;")
    except csv.Error:
        dialecte = csv.excel
    lecteur = csv.DictReader(io.StringIO(texte), dialect=dialecte)
    entetes = [h.strip().lower() for h in (lecteur.fieldnames or [])]
    manquantes = [c for c in COLONNES if c not in entetes]
    if manquantes:
        raise ErreurCSV(f"Colonnes manquantes : {', '.join(manquantes)}")
    lecteur.fieldnames = entetes
    return list(lecteur)


def enregistrer(db: Session, donnees: FormationIn, ancienne: Formation | None) -> Formation:
    """Ajoute une formation, ou réactive celle de même titre qui avait été supprimée."""
    if ancienne is None:
        formation = Formation(**donnees.model_dump())
        db.add(formation)
        return formation
    for cle, valeur in donnees.model_dump().items():
        setattr(ancienne, cle, valeur)
    ancienne.active = True
    return ancienne


def importer_formations(db: Session, contenu: bytes) -> dict:
    lignes = lire_csv(contenu)
    existantes = {f.titre.lower(): f for f in db.query(Formation).all()}
    titres_fichier: set[str] = set()
    erreurs, importees = [], 0

    for numero, ligne in enumerate(lignes, start=2):  # ligne 1 = en-têtes
        try:
            donnees = FormationIn(
                titre=ligne.get("titre") or "",
                description=ligne.get("description") or "",
                prerequis=_liste(ligne.get("prerequis")),
                competences=_liste(ligne.get("competences")),
                niveau=(ligne.get("niveau") or "").strip().lower(),
                duree_heures=int(float(ligne.get("duree_heures") or 0)),
                domaine=ligne.get("domaine") or "",
                modalite=(ligne.get("modalite") or "").strip().lower(),
            )
        except (ValidationError, ValueError, OverflowError) as e:  # OverflowError : durée « inf »
            if isinstance(e, ValidationError):
                msg = "; ".join(f"{'.'.join(map(str, err['loc']))} : {err['msg']}" for err in e.errors())
            else:
                msg = "duree_heures doit être un nombre"
            erreurs.append({"ligne": numero, "titre": ligne.get("titre"), "erreur": msg})
            continue
        cle = donnees.titre.lower()
        ancienne = existantes.get(cle)
        if cle in titres_fichier or (ancienne and ancienne.active):
            erreurs.append({"ligne": numero, "titre": donnees.titre, "erreur": "Doublon : titre déjà présent"})
            continue
        titres_fichier.add(cle)
        enregistrer(db, donnees, ancienne)
        importees += 1

    db.commit()
    return {"lignes_lues": len(lignes), "importees": importees, "rejetees": len(erreurs), "erreurs": erreurs}

"""Schémas Pydantic : validation des entrées et format des sorties JSON."""
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Niveau = Literal["debutant", "intermediaire", "avance"]
Modalite = Literal["presentiel", "en_ligne", "hybride"]
Role = Literal["etudiant", "gestionnaire", "admin"]
TypeFeedback = Literal["utile", "non_pertinent", "deja_suivi"]


T = TypeVar("T")


# ---------- Enveloppe commune des réponses ----------
class Reponse(BaseModel, Generic[T]):
    """Toute réponse réussie : {"success": true, "data": ..., "message": "..."}."""
    success: Literal[True] = True
    data: T
    message: str = ""


class DetailErreur(BaseModel):
    code: str
    message: str
    details: list[dict] = []


class ReponseErreur(BaseModel):
    """Toute erreur : {"success": false, "error": {...}}."""
    success: Literal[False] = False
    error: DetailErreur


def ok(data, message: str = "") -> dict:
    return {"success": True, "data": data, "message": message}


def _nettoyer_liste(valeurs: list[str]) -> list[str]:
    vus, resultat = set(), []
    for v in valeurs:
        v = " ".join(str(v).strip().lower().split())
        if v and v not in vus:
            if len(v) > 60:
                raise ValueError(f"Élément trop long (60 caractères max) : {v[:20]}…")
            vus.add(v)
            resultat.append(v)
    return resultat


# ---------- Authentification ----------
class InscriptionIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$", max_length=255)
    nom: str = Field("", max_length=120)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def _limite_bcrypt(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:  # un caractère accentué occupe plusieurs octets
            raise ValueError("Mot de passe trop long (72 octets maximum)")
        return v


class UtilisateurOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    nom: str
    role: Role
    actif: bool


class JetonOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Role


class ReponseJeton(Reponse[JetonOut]):
    """Le jeton est aussi à la racine : la norme OAuth2 (bouton « Authorize » de Swagger) l'exige."""
    access_token: str
    token_type: str = "bearer"


class UtilisateurAdminIn(InscriptionIn):
    role: Role = "etudiant"


class UtilisateurPatch(BaseModel):
    role: Role | None = None
    actif: bool | None = None


# ---------- Profil ----------
class ProfilIn(BaseModel):
    niveau: Niveau = "debutant"
    competences: list[str] = Field(default_factory=list, max_length=50)
    interets: list[str] = Field(default_factory=list, max_length=20)
    objectifs: str = Field("", max_length=500)
    disponibilite: int = Field(0, ge=0, le=60, description="Heures disponibles par semaine")

    @field_validator("competences", "interets")
    @classmethod
    def _listes(cls, v: list[str]) -> list[str]:
        return _nettoyer_liste(v)

    @field_validator("objectifs")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class ProfilOut(ProfilIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    utilisateur_id: int
    mis_a_jour_le: datetime | None = None


# ---------- Formation ----------
class FormationIn(BaseModel):
    titre: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=3000)
    prerequis: list[str] = Field(default_factory=list, max_length=20)
    competences: list[str] = Field(default_factory=list, min_length=1, max_length=30)
    niveau: Niveau
    duree_heures: int = Field(gt=0, le=1000)
    domaine: str = Field(min_length=2, max_length=80)
    modalite: Modalite

    @field_validator("prerequis", "competences")
    @classmethod
    def _listes(cls, v: list[str]) -> list[str]:
        return _nettoyer_liste(v)

    @field_validator("titre", "description")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("domaine")
    @classmethod
    def _domaine(cls, v: str) -> str:
        return " ".join(v.strip().lower().split())


class FormationOut(FormationIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class PageFormations(BaseModel):
    total: int
    page: int
    taille: int
    items: list[FormationOut]


class RapportImport(BaseModel):
    lignes_lues: int
    importees: int
    rejetees: int
    erreurs: list[dict]


# ---------- Recommandations ----------
class RecommandationIn(BaseModel):
    k: int = Field(5, ge=1, le=20)
    domaine: str | None = Field(None, max_length=80)
    modalite: Modalite | None = None


class Explication(BaseModel):
    competences_communes: list[str]
    prerequis_manquants: list[str]
    raisons: list[str]
    details_score: dict[str, float]


class ItemOut(BaseModel):
    rang: int
    score: float
    pourcentage: int
    formation: FormationOut
    explication: Explication


class RecommandationOut(BaseModel):
    id: int
    cree_le: datetime
    mode: str
    message: str
    duree_ms: float
    avertissement: str = (
        "Le score indique la proximité entre votre profil et la formation ; "
        "il ne garantit pas la qualité de la formation ni votre réussite."
    )
    competences_inconnues: list[str] = []
    items: list[ItemOut]


class RecommandationResume(BaseModel):
    id: int
    cree_le: datetime
    mode: str
    nb_items: int
    consultee: bool


# ---------- Feedback / sélection ----------
class FeedbackIn(BaseModel):
    recommandation_id: int = Field(gt=0)
    formation_id: int = Field(gt=0)
    type: TypeFeedback


class FeedbackOut(FeedbackIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class FeedbackDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: TypeFeedback
    cree_le: datetime
    formation: FormationOut


# ---------- Parcours ----------
class EtapeOut(BaseModel):
    ordre: int
    formation: FormationOut
    prepare: list[str] = Field(description="Prérequis manquants apportés par cette étape")
    objectif: bool


class ParcoursOut(BaseModel):
    objectif: FormationOut
    etapes: list[EtapeOut]
    duree_totale_heures: int
    semaines_estimees: int | None = Field(description="Selon la disponibilité déclarée ; vide si elle est nulle")
    prerequis_non_couverts: list[str]
    avertissement: str = (
        "Parcours indicatif, construit à partir des compétences déclarées et des prérequis du catalogue."
    )


class SelectionIn(BaseModel):
    formation_id: int = Field(gt=0)


class SelectionOut(BaseModel):
    id: int
    cree_le: datetime
    formation: FormationOut


# ---------- Paramètres du service (administrateur) ----------
class Parametres(BaseModel):
    seuil_similarite: float = Field(0.05, ge=0, le=1, description="Similarité minimale pour recommander")
    quota_recommandations_par_minute: int = Field(10, ge=1, le=1000)
    poids_similarite: float = Field(0.55, ge=0, le=1)
    poids_niveau: float = Field(0.15, ge=0, le=1)
    poids_prerequis: float = Field(0.15, ge=0, le=1)
    poids_domaine: float = Field(0.15, ge=0, le=1)
    poids_duree: float = Field(0.10, ge=0, le=1, description="Pénalité appliquée aux formations trop longues")
    poids_collaboratif: float = Field(0.10, ge=0, le=1, description="Bonus tiré des choix d'étudiants proches (0 = désactivé)")

    @model_validator(mode="after")
    def _somme_des_poids(self):
        somme = self.poids_similarite + self.poids_niveau + self.poids_prerequis + self.poids_domaine
        if abs(somme - 1) > 0.001:
            raise ValueError(f"Les poids similarité, niveau, prérequis et domaine doivent totaliser 1 (ici {somme:.2f})")
        return self

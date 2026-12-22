"""Modèle de données (tables SQLAlchemy)."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def maintenant():
    return datetime.now(timezone.utc)


class Utilisateur(Base):
    __tablename__ = "utilisateurs"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(120), default="")
    mot_de_passe_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="etudiant")  # etudiant | gestionnaire | admin
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    profil: Mapped["Profil"] = relationship(back_populates="utilisateur", uselist=False)


class Profil(Base):
    __tablename__ = "profils"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id"), unique=True)
    niveau: Mapped[str] = mapped_column(String(20), default="debutant")
    competences: Mapped[list] = mapped_column(JSON, default=list)
    interets: Mapped[list] = mapped_column(JSON, default=list)
    objectifs: Mapped[str] = mapped_column(Text, default="")
    disponibilite: Mapped[int] = mapped_column(Integer, default=0)  # heures par semaine
    mis_a_jour_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, onupdate=maintenant)

    utilisateur: Mapped[Utilisateur] = relationship(back_populates="profil")


class Formation(Base):
    __tablename__ = "formations"
    id: Mapped[int] = mapped_column(primary_key=True)
    titre: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text)
    prerequis: Mapped[list] = mapped_column(JSON, default=list)
    competences: Mapped[list] = mapped_column(JSON, default=list)  # compétences visées
    niveau: Mapped[str] = mapped_column(String(20))
    duree_heures: Mapped[int] = mapped_column(Integer)
    domaine: Mapped[str] = mapped_column(String(80), index=True)
    modalite: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class Recommandation(Base):
    __tablename__ = "recommandations"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id"), index=True)
    profil_snapshot: Mapped[dict] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String(20), default="contenu")  # contenu | repli
    message: Mapped[str] = mapped_column(Text, default="")
    duree_ms: Mapped[float] = mapped_column(Float, default=0)
    consultee: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    items: Mapped[list["RecommandationItem"]] = relationship(
        back_populates="recommandation", cascade="all, delete-orphan", order_by="RecommandationItem.rang"
    )


class RecommandationItem(Base):
    __tablename__ = "recommandation_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    recommandation_id: Mapped[int] = mapped_column(ForeignKey("recommandations.id"), index=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formations.id"))
    rang: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    explication: Mapped[dict] = mapped_column(JSON)

    recommandation: Mapped[Recommandation] = relationship(back_populates="items")
    formation: Mapped[Formation] = relationship()


class Feedback(Base):
    __tablename__ = "feedbacks"
    __table_args__ = (UniqueConstraint("utilisateur_id", "formation_id", name="uq_feedback_user_formation"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id"), index=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formations.id"))
    recommandation_id: Mapped[int] = mapped_column(ForeignKey("recommandations.id"))
    type: Mapped[str] = mapped_column(String(20))  # utile | non_pertinent | deja_suivi
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, onupdate=maintenant)

    formation: Mapped[Formation] = relationship()


class Selection(Base):
    __tablename__ = "selections"
    __table_args__ = (UniqueConstraint("utilisateur_id", "formation_id", name="uq_selection"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateurs.id"), index=True)
    formation_id: Mapped[int] = mapped_column(ForeignKey("formations.id"))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    formation: Mapped[Formation] = relationship()


class Parametre(Base):
    __tablename__ = "parametres"
    cle: Mapped[str] = mapped_column(String(60), primary_key=True)
    valeur: Mapped[float] = mapped_column(Float)


class Journal(Base):
    __tablename__ = "journaux"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    methode: Mapped[str] = mapped_column(String(10))
    endpoint: Mapped[str] = mapped_column(String(255))
    code_http: Mapped[int] = mapped_column(Integer)
    duree_ms: Mapped[float] = mapped_column(Float)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

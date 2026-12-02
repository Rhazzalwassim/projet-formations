"""Configuration de l'application : lue depuis le fichier .env (jamais versionné)."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RACINE_PROJET = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    SECRET_KEY: str = "changez_moi"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    DATABASE_URL: str = "sqlite:///./formations.db"
    RATE_LIMIT_RECO: str = "10/minute"
    # Moteur de similarité : "tfidf" (par défaut) ou "embeddings" (sentence-transformers)
    MOTEUR: str = "tfidf"
    # Seuil de similarité en dessous duquel une formation n'est pas recommandée
    SEUIL_SIMILARITE: float = 0.05
    TAILLE_MAX_CSV_KO: int = 2048

    model_config = SettingsConfigDict(
        env_file=(str(RACINE_PROJET / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

"""Configuration de l'application : lue depuis le fichier .env (jamais versionné)."""
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RACINE_PROJET = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # Obligatoire et sans valeur par défaut : l'API refuse de démarrer sans clé secrète valable
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    DATABASE_URL: str = "sqlite:///./formations.db"
    # Limites de débit
    RATE_LIMIT_RECO: str = "10/minute"  # par étudiant ; modifiable ensuite par l'administrateur
    RATE_LIMIT_LOGIN: str = "5/minute"  # échecs de connexion par compte et adresse IP
    RATE_LIMIT_INSCRIPTION: str = "20/minute"  # par adresse IP
    RATE_LIMIT_IMPORT: str = "10/minute"  # par gestionnaire
    # Moteur de similarité : "tfidf" (par défaut) ou "embeddings" (sentence-transformers)
    MOTEUR: str = "tfidf"
    # Seuil de similarité en dessous duquel une formation n'est pas recommandée
    SEUIL_SIMILARITE: float = 0.05
    TAILLE_MAX_CSV_KO: int = 2048
    # Durée de conservation des journaux d'appels (base et fichier)
    CONSERVATION_JOURNAUX_JOURS: int = 90

    model_config = SettingsConfigDict(
        env_file=(str(RACINE_PROJET / ".env"), ".env"),
        env_file_encoding="utf-8-sig",  # tolère le BOM ajouté par PowerShell
        extra="ignore",
        hide_input_in_errors=True,  # ne jamais afficher la clé dans un message d'erreur
    )

    @field_validator("SECRET_KEY")
    @classmethod
    def _cle_valable(cls, v: str) -> str:
        if v == "changez_moi" or len(v) < 32:
            raise ValueError(
                "SECRET_KEY doit être une valeur aléatoire d'au moins 32 caractères : "
                'python -c "import secrets; print(secrets.token_hex(32))"'
            )
        return v


settings = Settings()

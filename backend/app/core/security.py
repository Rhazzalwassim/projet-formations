"""Sécurité : hachage des mots de passe (bcrypt), jetons JWT et contrôle des rôles."""
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Utilisateur

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def hacher_mot_de_passe(mot_de_passe: str) -> str:
    return bcrypt.hashpw(mot_de_passe.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verifier_mot_de_passe(mot_de_passe: str, hash_: str) -> bool:
    try:
        return bcrypt.checkpw(mot_de_passe.encode("utf-8"), hash_.encode("utf-8"))
    except ValueError:
        return False


def creer_jeton(utilisateur: Utilisateur) -> str:
    emission = datetime.now(timezone.utc)
    expiration = emission + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    donnees = {"sub": str(utilisateur.id), "role": utilisateur.role, "iat": emission, "exp": expiration}
    return jwt.encode(donnees, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decoder_jeton(jeton: str) -> dict | None:
    try:
        return jwt.decode(jeton, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


def utilisateur_courant(jeton: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Utilisateur:
    erreur = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Jeton invalide ou expiré",
        headers={"WWW-Authenticate": "Bearer"},
    )
    donnees = decoder_jeton(jeton)
    if not donnees or "sub" not in donnees:
        raise erreur
    utilisateur = db.get(Utilisateur, int(donnees["sub"]))
    if utilisateur is None or not utilisateur.actif:
        raise erreur
    # SQLite peut réattribuer l'identifiant d'un compte supprimé : un jeton plus ancien que le compte est refusé
    if donnees.get("iat", 0) < int(utilisateur.cree_le.replace(tzinfo=timezone.utc).timestamp()):
        raise erreur
    return utilisateur


def exiger_roles(*roles: str):
    """Dépendance : refuse l'accès (403) si le rôle de l'utilisateur n'est pas autorisé."""

    def verifier(utilisateur: Utilisateur = Depends(utilisateur_courant)) -> Utilisateur:
        if utilisateur.role not in roles:
            raise HTTPException(status_code=403, detail="Accès refusé : rôle insuffisant")
        return utilisateur

    return verifier


def cle_limite(request: Request) -> str:
    """Clé de limitation de débit : l'utilisateur (via son jeton), sinon l'adresse IP."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        donnees = decoder_jeton(auth[7:])
        if donnees and "sub" in donnees:
            return f"user:{donnees['sub']}"
    return request.client.host if request.client else "inconnu"

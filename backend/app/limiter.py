"""Limitation de débit : par utilisateur connecté, sinon par adresse IP."""
from fastapi import HTTPException, Request
from limits import parse
from slowapi import Limiter

from app.config import settings
from app.core.security import cle_limite

limiter = Limiter(key_func=cle_limite)
LIMITE_LOGIN = parse(settings.RATE_LIMIT_LOGIN)


def _cle_login(request: Request, email: str) -> tuple[str, str, str]:
    return "login", email, request.client.host if request.client else "inconnu"


def verifier_essais_login(request: Request, email: str) -> None:
    """429 si trop d'échecs récents pour ce compte (protection contre la force brute)."""
    if not limiter.limiter.test(LIMITE_LOGIN, *_cle_login(request, email)):
        raise HTTPException(status_code=429, detail="Trop d'échecs de connexion : réessayez dans une minute")


def compter_echec_login(request: Request, email: str) -> None:
    limiter.limiter.hit(LIMITE_LOGIN, *_cle_login(request, email))

"""Limitation du nombre de requêtes (par utilisateur connecté, sinon par adresse IP)."""
from slowapi import Limiter

from app.core.security import cle_limite

limiter = Limiter(key_func=cle_limite)

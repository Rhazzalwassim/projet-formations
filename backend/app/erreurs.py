"""Gestion centralisée des erreurs : toutes ont la forme
{"success": false, "error": {"code": "...", "message": "...", "details": [...]}}"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.recommender import MoteurIndisponible

CODES = {
    400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT", 413: "PAYLOAD_TOO_LARGE", 422: "VALIDATION_ERROR", 429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR", 503: "SERVICE_UNAVAILABLE",
}


def reponse_erreur(statut: int, message: str, details: list | None = None, headers=None) -> JSONResponse:
    return JSONResponse(
        status_code=statut, headers=headers,
        content={"success": False, "error": {
            "code": CODES.get(statut, f"HTTP_{statut}"), "message": message, "details": details or []}},
    )


def installer_gestionnaires(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def erreur_http(_: Request, exc: StarletteHTTPException):
        return reponse_erreur(exc.status_code, str(exc.detail), headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def erreur_validation(_: Request, exc: RequestValidationError):
        details = [
            {"champ": ".".join(str(x) for x in e["loc"] if x != "body"), "message": e["msg"].removeprefix("Value error, ")}
            for e in exc.errors()
        ]
        # Un corps JSON illisible est une requête mal formée (400), pas une règle non respectée (422)
        if any(e["type"] == "json_invalid" for e in exc.errors()):
            return reponse_erreur(400, "Corps JSON mal formé", details)
        return reponse_erreur(422, "Données invalides", details)

    @app.exception_handler(RateLimitExceeded)
    async def erreur_quota(_: Request, exc: RateLimitExceeded):
        return reponse_erreur(429, f"Trop de requêtes : limite {exc.detail}")

    @app.exception_handler(MoteurIndisponible)
    async def erreur_moteur(_: Request, exc: MoteurIndisponible):
        return reponse_erreur(503, str(exc))

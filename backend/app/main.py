"""Point d'entrée de l'API : uvicorn app.main:app --reload --port 8000"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import middleware_journal
from app.database import init_db
from app.limiter import limiter
from app.routers import admin, auth, formations, profils, recommandations


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="API intelligente de recommandation de formations",
    description=(
        "Mini-projet 02 — EMSI 5IIR IADATA2. Construit un profil apprenant et recommande des formations "
        "en expliquant les critères du classement (TF-IDF + similarité cosinus + règles + feedback)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.middleware("http")(middleware_journal)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:8501"], allow_methods=["*"], allow_headers=["*"])


# ---------- Erreurs JSON structurées ----------
@app.exception_handler(StarletteHTTPException)
async def erreur_http(_: Request, exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": exc.status_code},
                        headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def erreur_validation(_: Request, exc: RequestValidationError):
    erreurs = [{"champ": ".".join(str(x) for x in e["loc"] if x != "body"), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Données invalides", "code": 422, "erreurs": erreurs})


@app.exception_handler(RateLimitExceeded)
async def erreur_quota(_: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"detail": f"Trop de requêtes : limite {exc.detail}", "code": 429})


for module in (auth, profils, formations, recommandations, admin):
    app.include_router(module.router)


@app.get("/", tags=["Santé"])
def racine():
    return {"service": "recommandation-formations", "version": "1.0.0", "documentation": "/docs"}


@app.get("/health", tags=["Santé"])
def sante():
    return {"statut": "ok"}

"""Point d'entrée de l'API : uvicorn app.main:app --reload --port 8000"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.logging import middleware_journal, purger_journaux
from app.database import init_db
from app.erreurs import installer_gestionnaires
from app.limiter import limiter
from app.routers import admin, auth, formations, profils, recommandations
from app.schemas import Reponse, ReponseErreur, ok


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    purger_journaux()
    yield


app = FastAPI(
    title="API intelligente de recommandation de formations",
    description=(
        "Mini-projet 02 — EMSI 5IIR IADATA2. Construit un profil apprenant et recommande des formations "
        "en expliquant les critères du classement (TF-IDF + similarité cosinus + règles + feedback)."
    ),
    version="1.0.0",
    lifespan=lifespan,
    responses={"4XX": {"model": ReponseErreur, "description": "Erreur de la requête"},
               "5XX": {"model": ReponseErreur, "description": "Erreur du service"}},
)

app.state.limiter = limiter
app.middleware("http")(middleware_journal)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:8501"], allow_methods=["*"], allow_headers=["*"])


installer_gestionnaires(app)

for module in (auth, profils, formations, recommandations, admin):
    app.include_router(module.router)


@app.get("/", tags=["Santé"], response_model=Reponse[dict])
def racine():
    return ok({"service": "recommandation-formations", "version": "1.0.0", "documentation": "/docs"})


@app.get("/health", tags=["Santé"], response_model=Reponse[dict])
def sante():
    return ok({"statut": "ok"}, "Service disponible")

# API intelligente de recommandation de formations

Mini-projet 02 · EMSI 5IIR IADATA2 · Wassim Rhazzal & Omar Bourezgui

Le service construit un **profil apprenant** puis recommande des formations pertinentes en **expliquant** le classement : compétences communes, prérequis manquants et raisons.

**Architecture :** Streamlit → API REST FastAPI → moteur de recommandation (TF-IDF + similarité cosinus + règles + feedback) → SQLite (SQLAlchemy)

## Installation (Windows / PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # puis remplacer SECRET_KEY
python -c "import secrets; print(secrets.token_hex(32))"
```

## Lancement

```powershell
# Terminal 1 : API
cd backend
python seed.py            # tables + comptes de démo + catalogue (python seed.py --reset pour repartir de zéro)
uvicorn app.main:app --reload --port 8000
```
Documentation interactive : http://localhost:8000/docs

```powershell
# Terminal 2 : interface
.\venv\Scripts\Activate.ps1
cd frontend
streamlit run streamlit_app.py
```
Interface : http://localhost:8501

### Comptes de démonstration (données fictives)

| Rôle | E-mail | Mot de passe |
|---|---|---|
| Étudiant | etudiant1@demo.ma | Etudiant1234! |
| Étudiant | etudiant2@demo.ma | Etudiant1234! |
| Gestionnaire | gestionnaire@demo.ma | Gestion1234! |
| Admin | admin@demo.ma | Admin1234! |

## Endpoints principaux

| Méthode | Endpoint | Accès | Rôle |
|---|---|---|---|
| POST | /api/v1/auth/register · /auth/login · GET /auth/me | public / connecté | Inscription (étudiant), JWT |
| POST | /api/v1/profils | étudiant | Créer (201) ou mettre à jour (200) son profil |
| GET | /api/v1/profils/me · /profils/{id} | propriétaire / admin | Consulter un profil |
| GET | /api/v1/formations | connecté | Liste filtrée (domaine, niveau, modalite, duree_max, q) et paginée |
| POST/PUT/DELETE | /api/v1/formations | gestionnaire, admin | Gestion du catalogue |
| POST | /api/v1/formations/import | gestionnaire, admin | Import CSV + rapport qualité |
| POST | /api/v1/recommandations | étudiant (limité) | Générer des recommandations |
| GET | /api/v1/recommandations · /{id} | propriétaire / admin | Historique, détail et explications |
| POST | /api/v1/feedback | étudiant | utile / non_pertinent / deja_suivi |
| POST/GET | /api/v1/selections | étudiant | Formations choisies |
| GET | /api/v1/statistiques | gestionnaire, admin | Indicateurs d'usage |
| GET/POST/PATCH | /api/v1/admin/utilisateurs · GET /admin/journaux | admin | Comptes, rôles, journaux |

Les erreurs sont renvoyées en JSON : `{"detail": "...", "code": 4xx}` (401, 403, 404, 409, 413, 422, 429).

## Moteur de recommandation

1. Vectorisation **TF-IDF** (unigrammes et bigrammes, sans accents, mots vides français) des formations (titre, description, compétences, domaine) et du profil (compétences, intérêts, objectifs).
2. **Similarité cosinus** entre le profil et chaque formation.
3. Calcul du score : `0.55·similarité + 0.15·niveau + 0.15·prérequis + 0.15·domaine − 0.10·pénalité_durée + feedback`
4. Prise en compte du **feedback** : « déjà suivi » exclut la formation, « non pertinent » la pénalise de −0,30, « utile » donne +0,05 aux formations du même domaine.
5. **Cas limites** :
   - profil incomplet : mode « repli » (formations débutant les plus appréciées) ;
   - aucune correspondance (similarité inférieure au seuil) : liste vide et message ;
   - catalogue vide : 404 ;
   - compétences inconnues : ignorées et signalées.
6. Le score est présenté comme un **indicateur de proximité**, pas comme une garantie de qualité.

Option : `MOTEUR=embeddings` dans `.env` (après `pip install sentence-transformers`).

### Évaluation (8 profils de vérité terrain, 46 formations)

```powershell
cd backend
python -m app.services.evaluation               # ajouter --embeddings pour comparer
```

| Métrique | TF-IDF |
|---|---|
| précision@3 | 0.833 |
| précision@5 | 0.750 |
| rappel@5 | 0.750 |
| nDCG@5 | 0.783 |
| temps moyen | ≈ 5 ms |

## Tests

```powershell
cd backend
pytest -v
pytest --cov=app --cov-report=html
```
38 tests couvrent :
- l'authentification, les rôles, l'isolation entre étudiants, le quota (429) et la journalisation sans secret ;
- les profils complet, incomplet et avec compétences inconnues, la cohérence du classement, l'absence de résultats et le catalogue vide ;
- le feedback, les filtres, la pagination, l'import CSV (valide, mal formé, volumineux) et le temps de génération.

## Format du catalogue CSV

`titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite` (séparateur `,` ou `;`, encodage UTF-8)

- Les listes (`prerequis`, `competences`) sont séparées par `|`.
- `niveau` ∈ debutant, intermediaire, avance
- `modalite` ∈ presentiel, en_ligne, hybride

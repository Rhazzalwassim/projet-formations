# API intelligente de recommandation de formations

Mini-projet 02 · EMSI 5IIR IADATA2 · Wassim Rhazzal & Omar Bourezgui

Le service construit un **profil apprenant** puis recommande des formations pertinentes en **expliquant** le classement : compétences communes, prérequis manquants et raisons.

**Architecture :** Streamlit → API REST FastAPI → moteur de recommandation (TF-IDF + similarité cosinus + règles + feedback) → SQLite (SQLAlchemy)

## Installation (Windows / PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Ouvrir ensuite `.env` et compléter :
- `SECRET_KEY=` suivi de la valeur affichée (l'API refuse de démarrer sans clé d'au moins 32 caractères) ;
- `MDP_DEMO_ADMIN`, `MDP_DEMO_GESTIONNAIRE`, `MDP_DEMO_ETUDIANT` : mots de passe des comptes de démonstration (8 caractères minimum). Une valeur vide est remplacée par un mot de passe aléatoire, affiché une seule fois par `seed.py`.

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

| Rôle | E-mail | Mot de passe (dans `.env`) |
|---|---|---|
| Étudiant | etudiant1@demo.ma | `MDP_DEMO_ETUDIANT` |
| Étudiant | etudiant2@demo.ma | `MDP_DEMO_ETUDIANT` |
| Gestionnaire | gestionnaire@demo.ma | `MDP_DEMO_GESTIONNAIRE` |
| Admin | admin@demo.ma | `MDP_DEMO_ADMIN` |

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
| POST/GET/DELETE | /api/v1/feedback | étudiant | Donner (utile / non_pertinent / deja_suivi), consulter ou annuler ses avis |
| GET | /api/v1/parcours | étudiant (limité) | Parcours de cours ordonnés selon les prérequis |
| POST/GET | /api/v1/selections | étudiant | Formations choisies |
| GET | /api/v1/statistiques | gestionnaire, admin | Indicateurs d'usage |
| GET/POST/PATCH/DELETE | /api/v1/admin/utilisateurs | admin | Comptes et rôles, suppression d'un compte et de ses données |
| GET/PUT | /api/v1/admin/parametres | admin | Seuil, quota et poids du score |
| GET | /api/v1/admin/journaux | admin | Journal des appels |

### Format des réponses

```json
{"success": true, "data": {"...": "..."}, "message": "Recommandations générées"}
{"success": false, "error": {"code": "VALIDATION_ERROR", "message": "Données invalides", "details": []}}
```

Codes d'erreur : 400, 401, 403, 404, 409, 413, 422, 429, 500 et 503 (moteur de recommandation indisponible). `POST /auth/login` renvoie aussi le jeton à la racine, comme l'exige la norme OAuth2.

### Limites de débit

- Recommandations : 10 par minute et par étudiant (réglable par l'administrateur).
- Connexion : 5 échecs par minute pour un même compte et une même adresse IP.
- Inscription : 20 par minute et par adresse IP ; import CSV : 10 par minute et par gestionnaire.

## Conservation et suppression des données

| Données | Conservation | Suppression |
|---|---|---|
| Journaux d'appels (base et `backend/logs/`) | 90 jours (`CONSERVATION_JOURNAUX_JOURS`) | Automatique : la base au démarrage de l'API, les fichiers par rotation quotidienne |
| Compte, profil, recommandations, avis, sélections | Tant que le compte existe | Définitive, par l'administrateur, à la demande de l'étudiant |
| Journaux d'un compte supprimé | Jusqu'à leur échéance | Anonymisés en base à la suppression du compte ; le fichier garde l'identifiant numérique, sans nom ni e-mail |
| Formation retirée | Désactivée, pour garder un historique cohérent | Réactivée si elle est ajoutée de nouveau |

Seules des données fictives doivent être utilisées pour les démonstrations.

## Moteur de recommandation

1. Vectorisation **TF-IDF** (unigrammes et bigrammes, sans accents, mots vides français) des formations (titre, description, compétences, domaine) et du profil (compétences, intérêts, objectifs).
2. **Similarité cosinus** entre le profil et chaque formation.
3. Calcul du score : `0.55·similarité + 0.15·niveau + 0.15·prérequis + 0.15·domaine − 0.10·pénalité_durée + 0.10·affinité_collaborative + feedback`
4. Prise en compte du **feedback** : « déjà suivi » exclut la formation, « non pertinent » la pénalise de −0,30, « utile » donne +0,05 aux formations du même domaine.
5. **Cas limites** :
   - profil incomplet : mode « repli » (formations débutant les plus appréciées) ;
   - aucune correspondance (similarité inférieure au seuil) : liste vide et message ;
   - catalogue vide : 404 ;
   - compétences inconnues : ignorées et signalées.
6. **Approche hybride** : les avis et sélections des étudiants aux choix proches (cosinus entre historiques) ajoutent un bonus d'au plus 0,10. Sans historique, le classement repose sur le contenu seul. Le gain de pertinence n'est pas mesuré : il faudrait de vraies données d'usage.
7. Les compétences des formations « déjà suivies » comptent comme prérequis acquis.
8. Le score est présenté comme un **indicateur de proximité**, pas comme une garantie de qualité.

### Parcours de formation (extension)

Pour chaque prérequis non maîtrisé, le service choisit une formation qui l'enseigne (compétence principale d'abord, puis le moins de prérequis à rattraper, la proximité au profil et la durée) et traite ses propres prérequis de la même façon. L'ordre obtenu est topologique : chaque cours vient après ceux qui le préparent. Les cycles sont évités et les prérequis introuvables signalés.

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
| temps moyen | 4 à 16 ms selon la machine |

## Tests

```powershell
cd backend
pytest -v
pytest --cov=app --cov-report=html
pytest -s -k percentile        # temps moyen et percentile 95
```
107 tests couvrent :
- l'ordre des parcours pour les 46 formations du catalogue, le filtrage collaboratif et l'annulation des avis ;
- les fonctions de prétraitement, chaque critère du score et les métriques (tests unitaires) ;
- le format des réponses, les erreurs 500 et 503, la force brute, les paramètres et la suppression des données ;
- l'authentification, les rôles, l'isolation entre étudiants, le quota (429) et la journalisation sans secret ;
- les profils complet, incomplet et avec compétences inconnues, la cohérence du classement, l'absence de résultats et le catalogue vide ;
- le feedback, les filtres, la pagination, l'import CSV (valide, mal formé, volumineux) et le temps de génération.

## Format du catalogue CSV

`titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite` (séparateur `,` ou `;`, encodage UTF-8)

- Les listes (`prerequis`, `competences`) sont séparées par `|`.
- `niveau` ∈ debutant, intermediaire, avance
- `modalite` ∈ presentiel, en_ligne, hybride

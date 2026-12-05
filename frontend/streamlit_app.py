"""Interface Streamlit : streamlit run streamlit_app.py
L'interface passe uniquement par l'API (jamais d'accès direct à la base)."""
import os

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000/api/v1")
NIVEAUX = {"debutant": "Débutant", "intermediaire": "Intermédiaire", "avance": "Avancé"}
MODALITES = {"en_ligne": "En ligne", "presentiel": "Présentiel", "hybride": "Hybride"}

st.set_page_config(page_title="Recommandation de formations", page_icon="🎓", layout="wide")


# ---------------- Appels API ----------------
def appel(methode: str, chemin: str, **kwargs):
    entetes = kwargs.pop("headers", {})
    if st.session_state.get("jeton"):
        entetes["Authorization"] = f"Bearer {st.session_state.jeton}"
    try:
        r = requests.request(methode, f"{API}{chemin}", headers=entetes, timeout=30, **kwargs)
    except requests.ConnectionError:
        st.error("Impossible de joindre l'API. Lancez d'abord : `uvicorn app.main:app --port 8000` dans le dossier backend.")
        st.stop()
    if r.status_code == 401 and st.session_state.get("jeton"):
        st.session_state.clear()
        st.warning("Session expirée : reconnectez-vous.")
        st.rerun()
    try:
        corps = r.json() if r.content else None
    except ValueError:
        corps = None
    return r.status_code, corps


def afficher_erreur(corps):
    if isinstance(corps, dict):
        st.error(corps.get("detail", "Erreur"))
        for e in corps.get("erreurs", []):
            st.caption(f"• {e['champ']} : {e['message']}")
    else:
        st.error("Erreur inattendue")


@st.cache_data(ttl=60)
def domaines(_jeton):
    code, corps = appel("get", "/formations/domaines")
    return corps if code == 200 else []


# ---------------- Connexion ----------------
def page_connexion():
    st.title("🎓 Recommandation intelligente de formations")
    st.write("Construisez votre profil et découvrez les formations adaptées à vos compétences et à vos objectifs.")
    onglet_co, onglet_ins = st.tabs(["Se connecter", "Créer un compte étudiant"])
    with onglet_co, st.form("connexion"):
        email = st.text_input("E-mail")
        mdp = st.text_input("Mot de passe", type="password")
        if st.form_submit_button("Connexion", type="primary"):
            code, corps = appel("post", "/auth/login", data={"username": email, "password": mdp})
            if code == 200:
                st.session_state.jeton = corps["access_token"]
                st.session_state.role = corps["role"]
                st.session_state.email = email
                st.rerun()
            afficher_erreur(corps)
        st.caption("Comptes de démo : etudiant1@demo.ma / Etudiant1234! · gestionnaire@demo.ma / Gestion1234! · admin@demo.ma / Admin1234!")
    with onglet_ins, st.form("inscription"):
        nom = st.text_input("Nom")
        email = st.text_input("E-mail ")
        mdp = st.text_input("Mot de passe (8 caractères minimum)", type="password")
        if st.form_submit_button("Créer mon compte"):
            code, corps = appel("post", "/auth/register", json={"email": email, "nom": nom, "password": mdp})
            if code == 201:
                st.success("Compte créé : vous pouvez vous connecter.")
            else:
                afficher_erreur(corps)


# ---------------- Profil (assistant en 3 étapes) ----------------
def page_profil():
    st.header("👤 Mon profil apprenant")
    code, profil = appel("get", "/profils/me")
    profil = profil if code == 200 else {}
    if "etape" not in st.session_state:
        st.session_state.etape = 1
        st.session_state.brouillon = {
            "niveau": profil.get("niveau", "debutant"), "competences": profil.get("competences", []),
            "interets": profil.get("interets", []), "objectifs": profil.get("objectifs", ""),
            "disponibilite": profil.get("disponibilite", 5),
        }
    b = st.session_state.brouillon
    etape = st.session_state.etape
    st.progress(etape / 3, text=f"Étape {etape} sur 3")

    if etape == 1:
        st.subheader("1. Niveau et compétences")
        b["niveau"] = st.radio("Votre niveau général", list(NIVEAUX), format_func=NIVEAUX.get,
                               index=list(NIVEAUX).index(b["niveau"]), horizontal=True)
        texte = st.text_area("Vos compétences (séparées par des virgules)", ", ".join(b["competences"]),
                             placeholder="python, sql, html, statistiques…")
        b["competences"] = [c.strip() for c in texte.split(",") if c.strip()]
    elif etape == 2:
        st.subheader("2. Domaines d'intérêt et objectifs")
        options = sorted(set(domaines(st.session_state.jeton)) | set(b["interets"]))
        b["interets"] = st.multiselect("Domaines qui vous intéressent", options, default=b["interets"])
        b["objectifs"] = st.text_area("Votre objectif professionnel", b["objectifs"], max_chars=500,
                                      placeholder="Ex. : devenir data scientist, travailler dans la cybersécurité…")
    else:
        st.subheader("3. Disponibilité")
        b["disponibilite"] = st.slider("Heures disponibles par semaine", 0, 40, int(b["disponibilite"]))
        st.write("**Récapitulatif de votre profil**")
        with st.container(border=True):
            r1, r2 = st.columns(2)
            r1.markdown(f"**Niveau :** {NIVEAUX[b['niveau']]}")
            r2.markdown(f"**Disponibilité :** {b['disponibilite']} h / semaine")
            st.markdown("**Compétences :** " + (" · ".join(f"`{c}`" for c in b["competences"]) or "_aucune_"))
            st.markdown("**Domaines d'intérêt :** " + (" · ".join(f"`{i}`" for i in b["interets"]) or "_aucun_"))
            st.markdown("**Objectif :** " + (b["objectifs"] or "_non renseigné_"))
            if not (b["competences"] or b["interets"] or b["objectifs"]):
                st.warning("Profil vide : vous recevrez des formations d'initiation par défaut.")

    g, _, d = st.columns([1, 3, 1])
    if etape > 1 and g.button("← Précédent"):
        st.session_state.etape -= 1
        st.rerun()
    if etape < 3 and d.button("Suivant →", type="primary"):
        st.session_state.etape += 1
        st.rerun()
    if etape == 3 and d.button("💾 Enregistrer", type="primary"):
        code, corps = appel("post", "/profils", json=b)
        if code in (200, 201):
            st.success("Profil enregistré ! Rendez-vous dans « Mes recommandations ».")
            st.session_state.etape = 1
        else:
            afficher_erreur(corps)


# ---------------- Catalogue ----------------
def fiche_formation(f: dict):
    st.markdown(f"**{f['domaine'].capitalize()}** · {NIVEAUX[f['niveau']]} · {f['duree_heures']} h · {MODALITES[f['modalite']]}")
    st.write(f["description"])
    st.write("**Compétences visées :** " + ", ".join(f["competences"]))
    st.write("**Prérequis :** " + (", ".join(f["prerequis"]) or "aucun"))


def page_catalogue():
    st.header("📚 Catalogue des formations")
    c1, c2, c3, c4, c5 = st.columns([2, 2, 2, 2, 3])
    dom = c1.selectbox("Domaine", ["Tous"] + domaines(st.session_state.jeton))
    niv = c2.selectbox("Niveau", ["Tous"] + list(NIVEAUX), format_func=lambda x: NIVEAUX.get(x, x))
    mod = c3.selectbox("Modalité", ["Toutes"] + list(MODALITES), format_func=lambda x: MODALITES.get(x, x))
    dmax = c4.number_input("Durée max (h)", 0, 1000, 0, step=5)
    q = c5.text_input("Recherche")
    params = {"taille": 100}
    if dom != "Tous": params["domaine"] = dom
    if niv != "Tous": params["niveau"] = niv
    if mod != "Toutes": params["modalite"] = mod
    if dmax: params["duree_max"] = dmax
    if q: params["q"] = q
    code, page = appel("get", "/formations", params=params)
    if code != 200:
        return afficher_erreur(page)
    st.caption(f"{page['total']} formation(s)")
    for f in page["items"]:
        with st.expander(f"{f['titre']} — {NIVEAUX[f['niveau']]}, {f['duree_heures']} h"):
            fiche_formation(f)
            if st.session_state.role == "etudiant" and st.button("➕ Sélectionner", key=f"sel{f['id']}"):
                c, corps = appel("post", "/selections", json={"formation_id": f["id"]})
                if c == 201:
                    st.success("Formation ajoutée à vos sélections")
                else:
                    afficher_erreur(corps)


# ---------------- Recommandations ----------------
def afficher_reco(reco: dict, interactif: bool = True):
    if reco["mode"] == "repli":
        st.warning(reco["message"])
    elif not reco["items"]:
        st.info(reco["message"])
    else:
        st.success(f"{reco['message']} (générées en {reco['duree_ms']:.0f} ms)")
    if reco.get("competences_inconnues"):
        st.caption("Compétences non reconnues dans le catalogue (ignorées) : " + ", ".join(reco["competences_inconnues"]))
    st.caption("ℹ️ " + reco["avertissement"])

    for item in reco["items"]:
        f, exp = item["formation"], item["explication"]
        with st.container(border=True):
            gauche, droite = st.columns([4, 1])
            gauche.subheader(f"#{item['rang']} · {f['titre']}")
            if reco["mode"] != "repli":
                droite.metric("Correspondance", f"{item['pourcentage']} %")
                droite.progress(min(item["pourcentage"], 100) / 100)
            gauche.caption(f"{f['domaine'].capitalize()} · {NIVEAUX[f['niveau']]} · {f['duree_heures']} h · {MODALITES[f['modalite']]}")
            a, b = st.columns(2)
            a.markdown("**✅ Compétences communes :** " + (", ".join(exp["competences_communes"]) or "—"))
            b.markdown("**⚠️ Prérequis manquants :** " + (", ".join(exp["prerequis_manquants"]) or "aucun"))
            st.markdown("**Pourquoi cette formation ?**\n" + "\n".join(f"- {r}" for r in exp["raisons"]))
            with st.expander("Détail du score et fiche formation"):
                if exp["details_score"]:
                    st.write(pd.DataFrame([exp["details_score"]]))
                fiche_formation(f)
            if interactif:
                k1, k2, k3, k4 = st.columns(4)
                for col, (typ, libelle) in zip((k1, k2, k3), [("utile", "👍 Utile"), ("non_pertinent", "👎 Non pertinent"), ("deja_suivi", "✔ Déjà suivi")]):
                    if col.button(libelle, key=f"{typ}-{reco['id']}-{f['id']}"):
                        c, corps = appel("post", "/feedback", json={"recommandation_id": reco["id"], "formation_id": f["id"], "type": typ})
                        if c == 201:
                            st.toast("Merci, votre avis est enregistré")
                        else:
                            afficher_erreur(corps)
                if k4.button("➕ Sélectionner", key=f"sel-{reco['id']}-{f['id']}"):
                    c, corps = appel("post", "/selections", json={"formation_id": f["id"]})
                    if c == 201:
                        st.toast("Formation sélectionnée")
                    else:
                        afficher_erreur(corps)


def page_recommandations():
    st.header("✨ Mes recommandations")
    c1, c2, c3 = st.columns(3)
    k = c1.slider("Nombre de formations", 1, 20, 5)
    dom = c2.selectbox("Limiter à un domaine", ["Tous"] + domaines(st.session_state.jeton))
    mod = c3.selectbox("Modalité", ["Toutes"] + list(MODALITES), format_func=lambda x: MODALITES.get(x, x))
    if st.button("Générer mes recommandations", type="primary"):
        corps = {"k": k}
        if dom != "Tous": corps["domaine"] = dom
        if mod != "Toutes": corps["modalite"] = mod
        code, reco = appel("post", "/recommandations", json=corps)
        if code == 201:
            st.session_state.derniere_reco = reco
        else:
            afficher_erreur(reco)
    if st.session_state.get("derniere_reco"):
        afficher_reco(st.session_state.derniere_reco)
        st.caption("Après vos retours, régénérez pour voir le classement ajusté.")


def page_historique():
    st.header("🕘 Historique")
    code, recos = appel("get", "/recommandations")
    t1, t2 = st.tabs(["Recommandations", "Formations sélectionnées"])
    with t1:
        if not recos:
            st.info("Aucune recommandation pour le moment.")
        for r in recos or []:
            etat = "consultée" if r["consultee"] else "nouvelle"
            with st.expander(f"#{r['id']} · {r['cree_le'][:16].replace('T', ' ')} · {r['nb_items']} formation(s) · {etat}"):
                c, detail = appel("get", f"/recommandations/{r['id']}")
                if c == 200:
                    afficher_reco(detail, interactif=False)
    with t2:
        code, sels = appel("get", "/selections")
        if sels:
            st.dataframe(pd.DataFrame([{"Formation": s["formation"]["titre"], "Domaine": s["formation"]["domaine"],
                                        "Durée (h)": s["formation"]["duree_heures"], "Sélectionnée le": s["cree_le"][:10]} for s in sels]),
                         hide_index=True, width="stretch")
        else:
            st.info("Aucune formation sélectionnée.")


# ---------------- Gestion du catalogue ----------------
def page_gestion():
    st.header("🛠️ Gestion du catalogue")
    t1, t2 = st.tabs(["Importer un CSV", "Ajouter une formation"])
    with t1:
        st.write("Colonnes : `titre, description, prerequis, competences, niveau, duree_heures, domaine, modalite` — listes séparées par `|`.")
        fichier = st.file_uploader("Fichier CSV (UTF-8)", type=["csv"])
        if fichier:
            try:
                st.dataframe(pd.read_csv(fichier, sep=None, engine="python").head(10), width="stretch")
            except Exception:
                st.warning("Aperçu impossible : le serveur vérifiera le fichier.")
            if st.button("Importer", type="primary"):
                code, rapport = appel("post", "/formations/import", files={"fichier": (fichier.name, fichier.getvalue(), "text/csv")})
                if code == 200:
                    st.success(f"{rapport['importees']} importée(s), {rapport['rejetees']} rejetée(s) sur {rapport['lignes_lues']} ligne(s)")
                    if rapport["erreurs"]:
                        st.dataframe(pd.DataFrame(rapport["erreurs"]), hide_index=True, width="stretch")
                    domaines.clear()
                else:
                    afficher_erreur(rapport)
    with t2, st.form("ajout"):
        titre = st.text_input("Titre")
        description = st.text_area("Description")
        a, b = st.columns(2)
        competences = a.text_input("Compétences visées (virgules)")
        prerequis = b.text_input("Prérequis (virgules)")
        c, d, e, f = st.columns(4)
        niveau = c.selectbox("Niveau", list(NIVEAUX), format_func=NIVEAUX.get)
        duree = d.number_input("Durée (h)", 1, 1000, 20)
        domaine = e.text_input("Domaine")
        modalite = f.selectbox("Modalité", list(MODALITES), format_func=MODALITES.get)
        if st.form_submit_button("Ajouter", type="primary"):
            corps = {"titre": titre, "description": description, "niveau": niveau, "duree_heures": int(duree),
                     "domaine": domaine, "modalite": modalite,
                     "competences": [x.strip() for x in competences.split(",") if x.strip()],
                     "prerequis": [x.strip() for x in prerequis.split(",") if x.strip()]}
            code, rep = appel("post", "/formations", json=corps)
            if code == 201:
                st.success(f"Formation « {rep['titre']} » ajoutée")
                domaines.clear()
            else:
                afficher_erreur(rep)


# ---------------- Tableau de bord ----------------
def page_statistiques():
    st.header("📊 Tableau de bord")
    code, s = appel("get", "/statistiques")
    if code != 200:
        return afficher_erreur(s)
    m = st.columns(5)
    m[0].metric("Formations actives", s["formations_actives"])
    m[1].metric("Recommandations", s["recommandations"])
    m[2].metric("Taux « utile »", f"{s['taux_utile'] * 100:.0f} %" if s["taux_utile"] is not None else "—")
    m[3].metric("Temps moyen", f"{s['temps_moyen_generation_ms']:.0f} ms")
    m[4].metric("Appels API", s["appels_api"], f"{s['erreurs_api']} erreurs", delta_color="off")
    g, d = st.columns(2)
    fb = pd.DataFrame({"Avis": ["Utile", "Non pertinent", "Déjà suivi"], "Nombre": list(s["feedbacks"].values())})
    if fb["Nombre"].sum() == 0:
        g.markdown("**Retours des étudiants**")
        g.info("Aucun avis pour le moment : les étudiants n'ont pas encore évalué de recommandation.")
    else:
        g.plotly_chart(px.bar(fb, x="Avis", y="Nombre", title="Retours des étudiants"), width="stretch")
    dom = pd.DataFrame(list(s["formations_par_domaine"].items()), columns=["Domaine", "Formations"]).sort_values("Formations")
    d.plotly_chart(px.bar(dom, x="Formations", y="Domaine", orientation="h", title="Catalogue par domaine"), width="stretch")
    g, d = st.columns(2)
    g.write("**Formations les plus recommandées**")
    if s["top_formations_recommandees"]:
        g.dataframe(pd.DataFrame(s["top_formations_recommandees"]), hide_index=True, width="stretch")
    else:
        g.caption("Aucune recommandation générée.")
    d.write("**Formations les plus sélectionnées**")
    if s["top_formations_selectionnees"]:
        d.dataframe(pd.DataFrame(s["top_formations_selectionnees"]), hide_index=True, width="stretch")
    else:
        d.caption("Aucune formation sélectionnée.")


# ---------------- Administration ----------------
def page_admin():
    st.header("🔐 Administration")
    t1, t2 = st.tabs(["Utilisateurs", "Journaux"])
    with t1:
        code, users = appel("get", "/admin/utilisateurs")
        if code == 200:
            st.dataframe(pd.DataFrame(users), hide_index=True, width="stretch")
            with st.form("modif"):
                a, b, c = st.columns(3)
                uid = a.selectbox("Utilisateur", [u["id"] for u in users], format_func=lambda i: next(u["email"] for u in users if u["id"] == i))
                role = b.selectbox("Rôle", ["etudiant", "gestionnaire", "admin"])
                actif = c.checkbox("Actif", True)
                if st.form_submit_button("Appliquer"):
                    code, rep = appel("patch", f"/admin/utilisateurs/{uid}", json={"role": role, "actif": actif})
                    if code == 200:
                        st.success("Utilisateur mis à jour")
                    else:
                        afficher_erreur(rep)
        with st.form("creer"):
            st.write("**Créer un compte**")
            a, b, c = st.columns(3)
            email = a.text_input("E-mail")
            mdp = b.text_input("Mot de passe", type="password")
            role = c.selectbox("Rôle ", ["gestionnaire", "admin", "etudiant"])
            if st.form_submit_button("Créer"):
                code, rep = appel("post", "/admin/utilisateurs", json={"email": email, "password": mdp, "role": role})
                if code == 201:
                    st.success("Compte créé")
                else:
                    afficher_erreur(rep)
    with t2:
        code, logs = appel("get", "/admin/journaux", params={"limite": 200})
        if code == 200:
            st.dataframe(pd.DataFrame(logs), hide_index=True, width="stretch")


# ---------------- Navigation ----------------
if not st.session_state.get("jeton"):
    page_connexion()
else:
    role = st.session_state.role
    pages = {"etudiant": {"Mon profil": page_profil, "Mes recommandations": page_recommandations,
                          "Catalogue": page_catalogue, "Historique": page_historique},
             "gestionnaire": {"Catalogue": page_catalogue, "Gestion du catalogue": page_gestion, "Tableau de bord": page_statistiques},
             "admin": {"Tableau de bord": page_statistiques, "Administration": page_admin,
                       "Catalogue": page_catalogue, "Gestion du catalogue": page_gestion}}[role]
    with st.sidebar:
        st.write(f"Connecté : **{st.session_state.email}**")
        st.caption(f"Rôle : {role}")
        choix = st.radio("Navigation", list(pages))
        if st.button("Se déconnecter"):
            st.session_state.clear()
            st.rerun()
    pages[choix]()

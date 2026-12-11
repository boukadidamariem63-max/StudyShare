import re
import unicodedata
from db import get_db

try:
    from ai.recommender import recommandations_pour
except ImportError:          # le recommender est optionnel
    recommandations_pour = None

STOP = {
    "je", "j", "tu", "il", "on", "nous", "vous", "moi", "mon", "mes", "ma", "ton", "tes",
    "un", "une", "des", "les", "le", "la", "de", "du", "en", "et", "ou", "au", "aux",
    "pour", "sur", "sous", "avec", "dans", "par", "ce", "ces", "que", "qui", "quoi",
    "est", "sont", "y", "a", "as", "ai", "cherche", "chercher", "recherche", "trouve",
    "trouver", "donne", "donner", "montre", "montrer", "besoin", "veux", "voudrais",
    "aimerais", "peux", "avez", "existe", "disponible", "svp", "stp", "merci",
    "bonjour", "salut", "ressource", "ressources", "document", "documents",
    "fichier", "fichiers", "niveau", "annee", "diplome", "quelque", "quelques", "chose",
    "ere", "eme", "ieme",
}
STOP_SUJET = {
    "apprendre", "mais", "ne", "pas", "aucun", "aucune", "cours", "td", "tp", "examen",
    "examens", "exercice", "exercices", "comprendre", "reviser", "revoir", "explique",
    "expliquer", "explication", "propos", "sais", "savoir", "comment", "faire",
    "introduction", "aide", "aider",
}
SYNONYMES_CATEGORIE = {
    "td": ["td", "exercice", "exercices", "travaux diriges"],
    "cours": ["cours", "support", "supports"],
    "examen": ["examen", "examens", "exam", "ds", "devoir", "devoirs"],
    "resume": ["resume", "resumes", "fiche", "fiches", "synthese"],
    "corrige": ["corrige", "corriges", "correction", "corrections"],
}
SALUTATIONS = {"bonjour", "salut", "hello", "salam", "bonsoir", "coucou", "hey"}
MOTS_RECO = {"recommande", "recommandation", "recommandations", "suggere", "suggestion",
             "suggestions", "conseille"}
MOTS_POPULAIRES = {"populaire", "populaires", "telecharge", "telecharges", "tendance"}

AIDE = ("Je suis StudyShare AI. Demande-moi par exemple : « un TD de réseaux », "
        "« cours de java 1ère année » ou « les plus téléchargées ». "
        "Si je ne trouve rien, je peux générer un cours avec l'IA.")


def norm(texte):
    t = unicodedata.normalize("NFD", (texte or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]", " ", t)).strip()


def deviner_sujet(message):
    gardes = []
    for mot in re.findall(r"\w+", message):
        n = norm(mot)
        if (len(n) < 2 or n in STOP or n in STOP_SUJET or n.isdigit()
                or re.fullmatch(r"[1-5](?:ere|eme|ieme|er|e)|l[1-5]", n)):
            continue
        gardes.append(mot)
    return " ".join(gardes)[:100]


def _referentiels():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id_matiere, nom FROM matiere")
            matieres = cur.fetchall()
            cur.execute("SELECT id_categorie, nom FROM categorie")
            categories = cur.fetchall()
            cur.execute("SELECT DISTINCT niveau FROM ressource")
            niveaux = [r["niveau"] for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT diplome FROM ressource")
            diplomes = [r["diplome"] for r in cur.fetchall()]
    finally:
        conn.close()
    return matieres, categories, niveaux, diplomes


def _detecter(msg, tokens, matieres, categories, niveaux, diplomes):
    padded = f" {msg} "
    filtres = {"matieres": [], "categories": [], "niveau": None, "diplome": None}
    utilises = set()

    for m in matieres:
        nom = norm(m["nom"])
        sig = [w for w in nom.split() if len(w) >= 4]
        trouve = f" {nom} " in padded or (
            sig and all(any(t.startswith(w[:5]) for t in tokens) for w in sig))
        if trouve:
            filtres["matieres"].append(m["id_matiere"])
            utilises.update(nom.split())
            utilises.update(t for t in tokens if any(t.startswith(w[:5]) for w in sig))

    for c in categories:
        nom = norm(c["nom"])
        cles = [nom] + SYNONYMES_CATEGORIE.get(nom, [])
        if any(f" {k} " in padded for k in cles):
            filtres["categories"].append(c["id_categorie"])
            for k in cles:
                utilises.update(k.split())

    m = re.search(r"\b([1-5])\s*(?:ere|eme|ieme|er|e)\b|\bl([1-5])\b|\b([1-5])\s*(?:annee|an)\b", msg)
    if m:
        n = next(g for g in m.groups() if g)
        for v in niveaux:
            if norm(v).startswith(n):
                filtres["niveau"] = v

    for d in diplomes:
        nd = norm(d)
        if nd and f" {nd} " in padded:
            filtres["diplome"] = d
            utilises.add(nd)

    return filtres, utilises


def _chercher(filtres, mots, limite=5):
    where, params = ["r.statut = 'publie'"], []
    if filtres["matieres"]:
        where.append("r.id_matiere IN (%s)" % ",".join(["%s"] * len(filtres["matieres"])))
        params += filtres["matieres"]
    if filtres["categories"]:
        where.append("r.id_categorie IN (%s)" % ",".join(["%s"] * len(filtres["categories"])))
        params += filtres["categories"]
    if filtres["niveau"]:
        where.append("r.niveau = %s")
        params.append(filtres["niveau"])
    if filtres["diplome"]:
        where.append("r.diplome = %s")
        params.append(filtres["diplome"])

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id_ressource, r.titre, r.description, r.niveau, r.diplome, "
                "r.nb_telechargements, m.nom AS matiere, c.nom AS categorie "
                "FROM ressource r "
                "JOIN matiere m ON r.id_matiere = m.id_matiere "
                "JOIN categorie c ON r.id_categorie = c.id_categorie "
                "WHERE " + " AND ".join(where) + " LIMIT 200", params)
            rows = list(cur.fetchall())
    finally:
        conn.close()

    if mots:
        racines = [w[:6] for w in mots]
        notes = []
        for r in rows:
            texte = norm(f"{r['titre']} {r['titre']} {r['description'] or ''}")
            hits = sum(1 for s in racines if s in texte)
            if hits:
                notes.append((hits, r["nb_telechargements"] or 0, r))
        notes.sort(key=lambda x: (x[0], x[1]), reverse=True)
        rows = [r for _, _, r in notes]
    else:
        rows = sorted(rows, key=lambda r: r["nb_telechargements"] or 0, reverse=True)
    return rows[:limite]
def _populaires(limite=5):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.id_ressource, r.titre, r.niveau, r.diplome, "
                "m.nom AS matiere, c.nom AS categorie "
                "FROM ressource r "
                "JOIN matiere m ON r.id_matiere = m.id_matiere "
                "JOIN categorie c ON r.id_categorie = c.id_categorie "
                "WHERE r.statut = 'publie' "
                "ORDER BY r.nb_telechargements DESC, r.nb_vues DESC LIMIT %s", (limite,))
            return cur.fetchall()
    finally:
        conn.close()


def repondre(message, user_id):
    msg = norm(message)
    tokens = msg.split()

    if not tokens:
        return {"reponse": AIDE, "ressources": [], "sujet_ia": None}

    if recommandations_pour and (MOTS_RECO & set(tokens) or "pour moi" in msg):
        rows = recommandations_pour(user_id, 5)
        txt = ("Voici des ressources qui pourraient t'intéresser :" if rows
               else "Je n'ai pas encore assez de données pour te recommander quelque chose.")
        return {"reponse": txt, "ressources": rows, "sujet_ia": None}

    if MOTS_POPULAIRES & set(tokens):
        rows = _populaires()
        txt = ("Les ressources les plus téléchargées :" if rows
               else "Il n'y a pas encore de ressources.")
        return {"reponse": txt, "ressources": rows, "sujet_ia": None}

    matieres, categories, niveaux, diplomes = _referentiels()
    filtres, utilises = _detecter(msg, tokens, matieres, categories, niveaux, diplomes)

    mots = [t for t in tokens
            if len(t) >= 3 and t not in STOP and t not in utilises and not t.isdigit()
            and not re.fullmatch(r"[1-5](?:ere|eme|ieme|er|e)|l[1-5]", t)]
    a_filtre = (filtres["matieres"] or filtres["categories"]
                or filtres["niveau"] or filtres["diplome"])

    if not a_filtre and not mots:
        if SALUTATIONS & set(tokens):
            return {"reponse": "Bonjour ! " + AIDE, "ressources": [], "sujet_ia": None}
        return {"reponse": AIDE, "ressources": [], "sujet_ia": None}

    rows = _chercher(filtres, mots)
    if rows:
        return {"reponse": f"J'ai trouvé {len(rows)} ressource(s) pour toi :",
                "ressources": rows, "sujet_ia": None}

    sujet = deviner_sujet(message)
    return {"reponse": "Je n'ai trouvé aucune ressource correspondante sur la plateforme.",
            "ressources": [], "sujet_ia": sujet if len(sujet) >= 3 else None}
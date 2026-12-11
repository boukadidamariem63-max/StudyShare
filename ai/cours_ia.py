import json

from ai.gemini_client import generer, IAErreur

NIVEAUX = ("1ère année", "2ème année", "3ème année")


def creer_cours(sujet, niveau, user_id):
    sujet = (sujet or "").strip()[:100]
    if len(sujet) < 3:
        raise IAErreur("Indique un sujet (3 caractères minimum).")
    if niveau not in NIVEAUX:
        niveau = NIVEAUX[0]
    prompt = (
        f"Tu es un enseignant universitaire. Rédige en français un cours structuré "
        f"sur le sujet suivant, niveau {niveau} d'école d'ingénieurs.\n"
        f"Sujet : {sujet}\n\n"
        "Structure : 1. Objectifs  2. Prérequis  3. Notions clés (avec définitions)  "
        "4. Exemples  5. Résumé  6. Trois exercices sans corrigé.\n"
        "Règles : reste factuel. N'invente ni liens, ni références bibliographiques, "
        "ni citations. Si tu n'es pas sûr d'un point, dis-le. 900 mots maximum. "
        "Texte brut, sans HTML."
    )
    return generer(prompt, user_id, temperature=0.4)


def _nettoyer_json(texte):
    texte = texte.strip()
    if texte.startswith("```"):
        texte = texte.strip("`").strip()
        if texte.lower().startswith("json"):
            texte = texte[4:].strip()
    return texte


def creer_qcm(cours, nombre, user_id):
    cours = (cours or "").strip()[:12000]
    if len(cours) < 100:
        raise IAErreur("Génère d'abord un cours.")
    nombre = max(3, min(int(nombre or 5), 8))
    prompt = (
        f"À partir du cours ci-dessous, crée {nombre} questions à choix multiple en français.\n"
        "Réponds uniquement avec du JSON : une liste d'objets de la forme "
        '{"question": "...", "choix": ["A", "B", "C", "D"], '
        '"bonne_reponse": 0, "explication": "..."}.\n'
        "Chaque question a exactement 4 choix ; bonne_reponse est l'indice (0 à 3) "
        "du bon choix. N'utilise que des informations présentes dans le cours.\n\n"
        f"COURS :\n\"\"\"\n{cours}\n\"\"\""
    )
    texte = generer(prompt, user_id, json_mode=True, temperature=0.3)
    try:
        data = json.loads(_nettoyer_json(texte))
    except json.JSONDecodeError:
        raise IAErreur("Le QCM généré est invalide. Réessaie.")
    if isinstance(data, dict):
        data = data.get("questions", [])

    valides = []
    for q in data if isinstance(data, list) else []:
        try:
            choix = [str(c) for c in q["choix"]]
            bonne = int(q["bonne_reponse"])
            if len(choix) == 4 and 0 <= bonne < 4 and str(q["question"]).strip():
                valides.append({
                    "question": str(q["question"]),
                    "choix": choix,
                    "bonne_reponse": bonne,
                    "explication": str(q.get("explication", "")),
                })
        except (KeyError, TypeError, ValueError):
            continue
    if not valides:
        raise IAErreur("Le QCM généré est inutilisable. Réessaie.")
    return valides


def repondre_question(cours, question, user_id):
    cours = (cours or "").strip()[:12000]
    question = (question or "").strip()[:300]
    if len(cours) < 100:
        raise IAErreur("Génère d'abord un cours.")
    if len(question) < 3:
        raise IAErreur("Écris ta question.")
    prompt = (
        "Tu es un assistant pédagogique. Réponds en français, de façon claire et courte, "
        "uniquement à partir du cours ci-dessous. Si la réponse n'y figure pas, "
        "dis-le au lieu d'inventer.\n\n"
        f"COURS :\n\"\"\"\n{cours}\n\"\"\"\n\nQUESTION : {question}"
    )
    return generer(prompt, user_id, temperature=0.2)
def resumer_cours(cours, user_id):
    cours = (cours or "").strip()[:12000]
    if len(cours) < 100:
        raise IAErreur("Génère d'abord un cours.")
    prompt = (
        "Résume en français le cours ci-dessous en 8 points clés maximum, courts et précis. "
        "N'ajoute aucune information absente du cours.\n\n"
        f"COURS :\n\"\"\"\n{cours}\n\"\"\""
    )
    return generer(prompt, user_id, temperature=0.2)
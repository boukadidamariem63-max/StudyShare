import os
import time
from datetime import date

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

MODELE = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MODELE_SECOURS = os.getenv("GEMINI_MODEL_SECOURS", "gemini-3.5-flash")
LIMITE_PAR_JOUR = int(os.getenv("IA_LIMITE_JOUR", "15"))

_client = None
_usage = {}   # {(id_utilisateur, "2026-12-11"): nombre_de_demandes}


class IAErreur(Exception):
    """Erreur dont le message peut être affiché à l'utilisateur."""


def _get_client():
    global _client
    if _client is None:
        cle = os.getenv("GEMINI_API_KEY")
        if not cle:
            raise IAErreur("Le service IA n'est pas configuré.")
        _client = genai.Client(api_key=cle)
    return _client


def _compter(user_id):
    aujourdhui = date.today().isoformat()
    for k in [k for k in _usage if k[1] != aujourdhui]:
        del _usage[k]                     # on oublie les jours passés
    cle = (user_id, aujourdhui)
    if _usage.get(cle, 0) >= LIMITE_PAR_JOUR:
        raise IAErreur(f"Limite atteinte : {LIMITE_PAR_JOUR} demandes IA par jour. "
                       "Réessaie demain.")
    _usage[cle] = _usage.get(cle, 0) + 1


def _rembourser(user_id):
    cle = (user_id, date.today().isoformat())
    if _usage.get(cle, 0) > 0:
        _usage[cle] -= 1


def generer(prompt, user_id, json_mode=False, temperature=0.4):
    """Envoie le prompt à Gemini (2 essais + modèle de secours si surcharge)."""
    _compter(user_id)
    config = types.GenerateContentConfig(
        temperature=temperature,
        response_mime_type="application/json" if json_mode else "text/plain",
    )
    essais = [MODELE, MODELE, MODELE_SECOURS]
    texte, msg = "", ""
    try:
        client = _get_client()
    except IAErreur:
        _rembourser(user_id)
        raise

    for i, modele in enumerate(essais):
        try:
            rep = client.models.generate_content(
                model=modele, contents=prompt, config=config)
            texte, msg = (rep.text or "").strip(), ""
            break
        except Exception as e:
            msg = str(e)
            print("ERREUR GEMINI :", modele, msg[:150])
            if ("503" in msg or "UNAVAILABLE" in msg) and i < len(essais) - 1:
                time.sleep(2)
                continue
            break

    if msg:
        _rembourser(user_id)
        if "503" in msg or "UNAVAILABLE" in msg:
            raise IAErreur("L'IA est surchargée en ce moment. Réessaie dans quelques secondes.")
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
            raise IAErreur("Le quota gratuit de l'IA est atteint pour le moment. "
                           "Réessaie dans quelques minutes.")
        if "404" in msg or "NOT_FOUND" in msg:
            raise IAErreur("Le modèle IA configuré n'existe pas. Vérifie GEMINI_MODEL.")
        if "API key" in msg or "403" in msg or "PERMISSION_DENIED" in msg:
            raise IAErreur("La clé de l'IA est refusée. Vérifie GEMINI_API_KEY.")
        raise IAErreur("Le service IA est indisponible pour le moment.")
    if not texte:
        _rembourser(user_id)
        raise IAErreur("L'IA n'a rien renvoyé. Reformule ta demande.")
    return texte
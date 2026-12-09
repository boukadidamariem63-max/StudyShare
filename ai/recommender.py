import time

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from db import get_db

STOP_FR = [
    "le", "la", "les", "un", "une", "des", "du", "de", "et", "en", "au", "aux",
    "pour", "par", "sur", "dans", "avec", "ce", "ces", "est", "sont", "que",
    "qui", "ou", "d", "l", "a", "à",
]
TTL = 300  # l'index est recalculé au plus toutes les 5 minutes
_cache = {"t": 0, "ids": [], "matrix": None}

SQL_BASE = (
    "SELECT r.id_ressource, r.titre, r.description, m.nom AS matiere, "
    "m.niveau AS niveau, c.nom AS categorie "
    "FROM ressource r "
    "JOIN matiere m ON r.id_matiere = m.id_matiere "
    "JOIN categorie c ON r.id_categorie = c.id_categorie "
)






def recommandations_pour(user_id, n=4):
    """Selon les favoris de l'utilisateur ; sinon, les ressources populaires."""
    _charger_si_besoin()
    ids, matrix = _cache["ids"], _cache["matrix"]

    favoris = _requete_ids("SELECT id_ressource FROM favori WHERE id_utilisateur = %s", (user_id,))
    siennes = _requete_ids("SELECT id_ressource FROM ressource WHERE id_auteur = %s", (user_id,))
    deja = set(favoris) | set(siennes)

    choisis = []
    indices = [ids.index(i) for i in favoris if i in ids]
    if indices and matrix is not None:
        profil = np.asarray(matrix[indices].mean(axis=0))
        scores = cosine_similarity(profil, matrix).ravel()
        ordre = scores.argsort()[::-1]
        choisis = [ids[k] for k in ordre if ids[k] not in deja and scores[k] > 0.05][:n]

    if len(choisis) < n:  # on complète avec les plus téléchargées
        populaires = _requete_ids(
            "SELECT id_ressource FROM ressource WHERE statut = 'publie' "
            "ORDER BY nb_telechargements DESC, nb_vues DESC LIMIT 20")
        for i in populaires:
            if i not in deja and i not in choisis:
                choisis.append(i)
            if len(choisis) >= n:
                break
    return _details(choisis)
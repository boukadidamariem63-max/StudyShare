# importation des modules nécessaires
import os
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for, flash,abort, send_from_directory)
from flask import Flask, session
from werkzeug.utils import secure_filename
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from db import get_db

import pymysql
import uuid

from flask import jsonify
from ai.chatbot import repondre

from flask import jsonify
from ai.gemini_client import IAErreur
from ai.cours_ia import creer_cours, creer_qcm, repondre_question, resumer_cours
from ai.chatbot import repondre

app = Flask(__name__)            #creation de l'application Flask
app.config.from_object(Config)        #definition de la configuration de l'application à partir de la classe Config
app.config["UPLOAD_FOLDER"] = os.path.join(app.root_path, "static", "uploads")    #donne à Flask le chemin complet du dossier static/uploads, pour que les fichiers soient toujours enregistrés au bon endroit.
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)  # creer le dossier de stockage des fichiers uploadés s'il n'existe pas

login_manager = LoginManager(app)      
login_manager.login_view = "login"    
@app.before_request
def memoriser_derniere_page():
    if (
        current_user.is_authenticated
        and request.method == "GET"
        # endpoint None = adresse qui n'existe pas (ex. requêtes automatiques de Chrome)
        and request.endpoint is not None
        # on ne mémorise pas les pages d'accueil, de connexion, ni les fichiers (voir, télécharger)
        and request.endpoint not in ("index", "login", "register", "logout", "static",
                                     "voir", "telecharger")
    ):
        session["derniere_page"] = request.full_path.rstrip("?")
# ================================================================
# 1) UTILISATEUR CONNECTÉ ET GESTION DE LA SESSION
#Cette classe représente un utilisateur connecté dans Flask-Login.
class User(UserMixin):
    def __init__(self, row):
        self.id = row["id_utilisateur"]
        self.nom = row["nom"]
        self.prenom = row["prenom"]
        self.email = row["email"]
        self.role = row["role"]
        self.statut = row["statut"]

# Flask-Login appelle cette fonction pour retrouver un utilisateur
# à partir de son identifiant enregistré dans la session.
@login_manager.user_loader
def load_user(user_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM utilisateur WHERE id_utilisateur = %s", (user_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return User(row) if row else None

# Il vérifie d’abord que l’utilisateur est connecté, puis que son rôle
# fait partie des rôles autorisés. Sinon, il renvoie une erreur HTTP 403
def role_required(*roles):
    def decorator(f):
        @wraps(f)
        @login_required
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return decorator

# ================================================================
# 2) ACCUEIL, INSCRIPTION, CONNEXION ET DÉCONNEXION
# Une route associe une adresse URL à une fonction Python.
@app.route("/")
def index():
    if current_user.is_authenticated:
        derniere_page = session.get("derniere_page")

        # On ignore une ancienne valeur invalide (requêtes automatiques de Chrome)
        if derniere_page and not derniere_page.startswith("/.well-known"):
            return redirect(derniere_page)

        if current_user.role == "etudiant":
            return redirect(url_for("espace_etudiant"))
        elif current_user.role == "professeur":
            return redirect(url_for("espace_professeur"))
        elif current_user.role == "admin":
            return redirect(url_for("espace_admin"))

    return render_template("index.html")
# Espace étudiant : recherche et consultation des ressources publiées,
# avec filtres (mot-clé, matière, niveau, catégorie) et favoris.
@app.route("/espace-etudiant")
@role_required("etudiant")
def espace_etudiant():
    uid = current_user.id
    # r.format est nécessaire pour afficher le bouton « Voir » dans les cartes
    sql = ("SELECT r.id_ressource AS id, r.titre, r.format, c.nom AS categorie, m.nom AS matiere, "
           "r.niveau, r.diplome, CONCAT(u.prenom, ' ', u.nom) AS auteur, r.date_publication, "
           "EXISTS(SELECT 1 FROM favori f WHERE f.id_ressource = r.id_ressource "
           "AND f.id_utilisateur = %s) AS est_favori "
           "FROM ressource r "
           "JOIN utilisateur u ON r.id_auteur = u.id_utilisateur "
           "JOIN matiere m ON r.id_matiere = m.id_matiere "
           "JOIN categorie c ON r.id_categorie = c.id_categorie "
           "WHERE r.statut = 'publie'")
    params = [uid]

    q = request.args.get("q", "").strip()
    if q:
        sql += " AND (r.titre LIKE %s OR r.description LIKE %s)"
        params += [f"%{q}%", f"%{q}%"]
    if request.args.get("matiere"):
        sql += " AND r.id_matiere = %s"
        params.append(request.args["matiere"])
    if request.args.get("niveau"):
        sql += " AND r.niveau = %s"
        params.append(request.args["niveau"])
    if request.args.get("diplome"):
        sql += " AND r.diplome = %s"
        params.append(request.args["diplome"])
    if request.args.get("categorie"):
        sql += " AND r.id_categorie = %s"
        params.append(request.args["categorie"])
    if request.args.get("favoris"):
        sql += (" AND EXISTS(SELECT 1 FROM favori f2 WHERE f2.id_ressource = r.id_ressource "
                "AND f2.id_utilisateur = %s)")
        params.append(uid)
    sql += " ORDER BY r.date_publication DESC"

    ressources, pagination = paginer(sql, params)
    matieres = run_read("SELECT id_matiere AS id, nom FROM matiere ORDER BY nom")
    categories = run_read("SELECT id_categorie AS id, nom FROM categorie ORDER BY nom")
    niveaux = ["1ère année", "2ème année", "3ème année"]
    diplomes = ["GT", "IDSD", "GII", "GEC"]
    nb_favoris = run_read("SELECT COUNT(*) AS n FROM favori WHERE id_utilisateur = %s",
                          (uid,), one=True)["n"]
    favoris_recents = run_read(
        "SELECT r.id_ressource AS id, r.titre FROM favori f "
        "JOIN ressource r ON r.id_ressource = f.id_ressource "
        "WHERE f.id_utilisateur = %s ORDER BY f.date_ajout DESC LIMIT 3", (uid,))
    return render_template("etudiant.html", ressources=ressources, pagination=pagination,
                           matieres=matieres, categories=categories, niveaux=niveaux,
                           diplomes=diplomes, nb_favoris=nb_favoris,
                           favoris_recents=favoris_recents)
# Espace professeur : ses publications, quelques statistiques et le formulaire de dépôt.
@app.route("/espace-professeur")
@role_required("professeur")
def espace_professeur():
    sql = ("SELECT r.id_ressource AS id, r.titre,r.format, r.id_auteur, r.nb_telechargements, "
           "r.date_publication, c.nom AS categorie, m.nom AS matiere, r.niveau, r.diplome, "
           "CONCAT(u.prenom, ' ', u.nom) AS auteur "
           "FROM ressource r "
           "JOIN utilisateur u ON r.id_auteur = u.id_utilisateur "
           "JOIN matiere m ON r.id_matiere = m.id_matiere "
           "JOIN categorie c ON r.id_categorie = c.id_categorie "
           "WHERE r.statut = 'publie'")
    params = []

    q = request.args.get("q", "").strip()
    if q:
        sql += " AND (r.titre LIKE %s OR r.description LIKE %s)"
        params += [f"%{q}%", f"%{q}%"]
    if request.args.get("matiere"):
        sql += " AND r.id_matiere = %s"
        params.append(request.args["matiere"])
    if request.args.get("niveau"):
        sql += " AND r.niveau = %s"
        params.append(request.args["niveau"])
    if request.args.get("diplome"):
        sql += " AND r.diplome = %s"
        params.append(request.args["diplome"])
    if request.args.get("categorie"):
        sql += " AND r.id_categorie = %s"
        params.append(request.args["categorie"])
    sql += " ORDER BY r.date_publication DESC"

    ressources, pagination = paginer(sql, params)

    # Statistiques personnelles du professeur (ses propres publications)
    mes = run_read(
        "SELECT COUNT(*) AS publications, "
        "COALESCE(SUM(nb_telechargements), 0) AS telechargements "
        "FROM ressource WHERE id_auteur = %s", (current_user.id,), one=True)
    nb_signalements = run_read(
        "SELECT COUNT(*) AS n FROM signalement s "
        "JOIN ressource r ON r.id_ressource = s.id_ressource "
        "WHERE r.id_auteur = %s AND s.traite = 0", (current_user.id,), one=True)["n"]
    stats = {"publications": mes["publications"],
             "telechargements": mes["telechargements"],
             "signalements": nb_signalements}

    matieres = run_read("SELECT id_matiere AS id, nom FROM matiere ORDER BY nom")
    categories = run_read("SELECT id_categorie AS id, nom FROM categorie ORDER BY nom")
    niveaux = ["1ère année", "2ème année", "3ème année"]
    diplomes = ["GT", "IDSD", "GII", "GEC"]
    return render_template("professeur.html", ressources=ressources, pagination=pagination, stats=stats,
                           matieres=matieres, categories=categories,
                           niveaux=niveaux, diplomes=diplomes)

# Page de statistiques de l'administrateur.
@app.route("/admin/statistiques")
@role_required("admin")
def statistiques():
    def avec_pct(lignes):
        """Ajoute un pourcentage (par rapport au maximum) pour dessiner les barres."""
        maxi = max([l["n"] for l in lignes], default=0) or 1
        for l in lignes:
            l["pct"] = round(l["n"] * 100 / maxi)
        return lignes

    totaux = run_read(
        "SELECT "
        "(SELECT COUNT(*) FROM utilisateur) AS utilisateurs, "
        "(SELECT COUNT(*) FROM ressource WHERE statut = 'publie') AS ressources, "
        "(SELECT COALESCE(SUM(nb_telechargements), 0) FROM ressource) AS telechargements, "
        "(SELECT COALESCE(SUM(nb_vues), 0) FROM ressource) AS vues, "
        "(SELECT COUNT(*) FROM signalement WHERE traite = 0) AS signalements",
        one=True)

    par_role = avec_pct(run_read(
        "SELECT role AS libelle, COUNT(*) AS n FROM utilisateur GROUP BY role ORDER BY n DESC"))
    par_niveau = avec_pct(run_read(
        "SELECT niveau AS libelle, COUNT(*) AS n FROM ressource "
        "WHERE statut = 'publie' GROUP BY niveau ORDER BY niveau"))
    par_diplome = avec_pct(run_read(
        "SELECT diplome AS libelle, COUNT(*) AS n FROM ressource "
        "WHERE statut = 'publie' GROUP BY diplome ORDER BY diplome"))
    par_categorie = avec_pct(run_read(
        "SELECT c.nom AS libelle, COUNT(*) AS n FROM ressource r "
        "JOIN categorie c ON c.id_categorie = r.id_categorie "
        "WHERE r.statut = 'publie' GROUP BY c.id_categorie, c.nom ORDER BY n DESC"))
    for l in par_categorie:
        l["couleur"] = couleur_categorie(l["libelle"])
    
    par_matiere = avec_pct(run_read(
        "SELECT m.nom AS libelle, COUNT(*) AS n FROM ressource r "
        "JOIN matiere m ON m.id_matiere = r.id_matiere "
        "WHERE r.statut = 'publie' GROUP BY m.id_matiere, m.nom ORDER BY n DESC LIMIT 8"))
    top_ressources = run_read(
        "SELECT r.id_ressource AS id, r.titre, r.nb_telechargements, r.nb_vues "
        "FROM ressource r WHERE r.statut = 'publie' "
        "ORDER BY r.nb_telechargements DESC, r.nb_vues DESC LIMIT 5")

    return render_template("statistiques.html", totaux=totaux, par_role=par_role,
                           par_niveau=par_niveau, par_diplome=par_diplome,
                           par_categorie=par_categorie, par_matiere=par_matiere,
                           top_ressources=top_ressources)


# Espace admin : liste de toutes les ressources (publiées ou masquées) avec filtres.
# Espace admin : liste de toutes les ressources (publiées ou masquées) avec filtres.
@app.route("/admin/ressources")
@role_required("admin")
def admin_ressources():
    # r.format est nécessaire pour afficher le bouton « Voir » seulement pour les fichiers lisibles
    sql = ("SELECT r.id_ressource AS id, r.titre, r.format, r.statut, r.niveau, r.diplome, "
           "c.nom AS categorie, m.nom AS matiere, "
           "CONCAT(u.prenom, ' ', u.nom) AS auteur, "
           "r.date_publication, r.nb_telechargements "
           "FROM ressource r "
           "JOIN utilisateur u ON r.id_auteur = u.id_utilisateur "
           "JOIN matiere m ON r.id_matiere = m.id_matiere "
           "JOIN categorie c ON r.id_categorie = c.id_categorie "
           "WHERE 1 = 1")
    params = []

    q = request.args.get("q", "").strip()
    if q:
        sql += " AND (r.titre LIKE %s OR r.description LIKE %s)"
        params += [f"%{q}%", f"%{q}%"]
    if request.args.get("matiere"):
        sql += " AND r.id_matiere = %s"
        params.append(request.args["matiere"])
    if request.args.get("niveau"):
        sql += " AND r.niveau = %s"
        params.append(request.args["niveau"])
    if request.args.get("diplome"):
        sql += " AND r.diplome = %s"
        params.append(request.args["diplome"])
    if request.args.get("categorie"):
        sql += " AND r.id_categorie = %s"
        params.append(request.args["categorie"])
    sql += " ORDER BY r.date_publication DESC"

    ressources, pagination = paginer(sql, params)
    matieres = run_read("SELECT id_matiere AS id, nom FROM matiere ORDER BY nom")
    categories = run_read("SELECT id_categorie AS id, nom FROM categorie ORDER BY nom")
    niveaux = ["1ère année", "2ème année", "3ème année"]
    diplomes = ["GT", "IDSD", "GII", "GEC"]
    return render_template("admin_ressources.html", ressources=ressources,
                           pagination=pagination, matieres=matieres,
                           categories=categories, niveaux=niveaux, diplomes=diplomes)

# Espace administrateur : comptes, rôles, signalements et référentiels.
@app.route("/espace-admin")
@role_required("admin")
def espace_admin():
    stats = {
        "utilisateurs": run_read("SELECT COUNT(*) AS n FROM utilisateur", one=True)["n"],
        "ressources": run_read("SELECT COUNT(*) AS n FROM ressource WHERE statut = 'publie'",
                               one=True)["n"],
        "signalements": run_read("SELECT COUNT(*) AS n FROM signalement WHERE traite = 0",
                                 one=True)["n"],
    }
    # Liste de tous les comptes (actif = 1 si le compte n'est pas bloqué)
    utilisateurs = run_read(
        "SELECT id_utilisateur AS id, prenom, nom, email, role, (statut = 'actif') AS actif "
        "FROM utilisateur ORDER BY date_inscription DESC")
    signalements = run_read(
        "SELECT s.id_signalement AS id, r.titre, s.motif,r.format, "
        "CONCAT(u.prenom, ' ', u.nom) AS signale_par, s.date_signalement "
        "FROM signalement s "
        "JOIN ressource r ON r.id_ressource = s.id_ressource "
        "JOIN utilisateur u ON u.id_utilisateur = s.id_utilisateur "
        "WHERE s.traite = 0 ORDER BY s.date_signalement DESC")
    categories = run_read("SELECT id_categorie AS id, nom FROM categorie ORDER BY nom")
    matieres = run_read("SELECT id_matiere AS id, nom FROM matiere ORDER BY nom")
    return render_template("admin.html", stats=stats, utilisateurs=utilisateurs,
                           signalements=signalements, categories=categories, matieres=matieres)


# Redirige l'utilisateur connecté vers l'espace qui correspond à son rôle.
@app.route("/espace")
@login_required
def espace():
    if current_user.role == "admin":
        return redirect(url_for("espace_admin"))
    if current_user.role == "professeur":
        return redirect(url_for("espace_professeur"))
    return redirect(url_for("espace_etudiant"))

# GET : afficher le formulaire d’inscription.
# POST : récupérer les champs envoyés par le formulaire et créer le compte.
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        nom = request.form["nom"].strip()
        prenom = request.form["prenom"].strip()
        email = request.form["email"].strip().lower()
        mdp = request.form["mot_de_passe"]
        role = request.form.get("role", "etudiant")
        # Toute valeur de rôle non autorisée est remplacée par "etudiant".
        if role not in ("etudiant", "professeur"):
            role = "etudiant"
        if len(mdp) < 8:
            flash("Le mot de passe doit contenir au moins 8 caractères.", "danger")
            return render_template("register.html")

        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM utilisateur WHERE email = %s", (email,))
                if cur.fetchone():
                    flash("Cet email est déjà utilisé.", "danger")
                    return render_template("register.html")
                cur.execute(
                    # Ajouter le nouvel utilisateur. Le mot de passe est haché
                    # avant stockage : on ne conserve pas le mot de passe en clair.                    
                    "INSERT INTO utilisateur (nom, prenom, email, mot_de_passe, role) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (nom, prenom, email, generate_password_hash(mdp), role),
                )
            conn.commit()
        finally:
            conn.close()

        flash("Compte créé, vous pouvez vous connecter.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        mdp = request.form["mot_de_passe"]

        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM utilisateur WHERE email = %s", (email,))
                row = cur.fetchone()
        finally:
            conn.close()

        if row and check_password_hash(row["mot_de_passe"], mdp):
            if row["statut"] == "bloque":
                flash("Votre compte est bloqué.", "danger")
                return render_template("login.html")

            login_user(User(row))
            flash("Connexion réussie.", "success")

            if row["role"] == "etudiant":
                return redirect(url_for("espace_etudiant"))

            elif row["role"] == "professeur":
                return redirect(url_for("espace_professeur"))

            elif row["role"] == "admin":
                return redirect(url_for("espace_admin"))

        flash("Email ou mot de passe incorrect.", "danger")

    return render_template("login.html")
# Déconnecter l’utilisateur et effacer sa session.
@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("index"))

# Route de test : accessible uniquement à un utilisateur ayant le rôle admin.
@app.route("/admin-test")
@role_required("admin")
def admin_test():
    return "Page réservée à l'administrateur."

# Route de test : accessible uniquement à un utilisateur ayant le rôle admin.
@app.errorhandler(403)
def forbidden(e):
    return "Accès interdit (403) : vous n'avez pas le droit d'ouvrir cette page.", 403

# ================================================================
# 3) FONCTION UTILITAIRE POUR LES ÉCRITURES SQL
# Réutilisable pour INSERT, UPDATE et DELETE.
# `params` contient les valeurs à insérer dans les marqueurs %s.
def run_write(sql, params):
    """Exécute un INSERT/UPDATE/DELETE. Renvoie False si la base refuse (ex. ligne encore utilisée)."""
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
        return True
    except pymysql.err.IntegrityError:
        conn.rollback()
        return False
    finally:
        conn.close()

# Fonction utilitaire pour les lectures SQL (SELECT).
# one=True renvoie une seule ligne (ou None), sinon la liste de toutes les lignes.
def run_read(sql, params=(), one=False):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone() if one else cur.fetchall()
    finally:
        conn.close()

PAR_PAGE = 9

def paginer(sql, params):
    """Découpe une requête SELECT en pages. Renvoie (lignes, infos_pagination)."""
    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    total = run_read("SELECT COUNT(*) AS n FROM (" + sql + ") AS t",
                     params, one=True)["n"]
    nb_pages = max(1, -(-total // PAR_PAGE))   # division arrondie au supérieur
    page = min(page, nb_pages)

    lignes = run_read(sql + " LIMIT %s OFFSET %s",
                      list(params) + [PAR_PAGE, (page - 1) * PAR_PAGE])

    # Filtres actuels (sans "page") pour les garder dans les liens
    args = request.args.to_dict()
    args.pop("page", None)

    return lignes, {"page": page, "nb_pages": nb_pages, "total": total, "args": args}
# Couleurs des catégories (badges et graphiques). Une catégorie inconnue
# reçoit une couleur de la liste par défaut, toujours la même pour un même nom.
COULEURS_CATEGORIES = {
    "Cours": "#1A098A",
    "TD": "#E7117C",
    "TP": "#3D1670",
    "Examen": "#D1078EAD",
    "Résumé": "#772A82",
    "Corrigé": "#0960BE",
}
COULEURS_PAR_DEFAUT = ["#E11D48", "#0284C7", "#772A82", "#DB2777", "#4F46E5", "#BE123C"]

def couleur_categorie(nom):
    if nom in COULEURS_CATEGORIES:
        return COULEURS_CATEGORIES[nom]
    return COULEURS_PAR_DEFAUT[sum(ord(c) for c in nom) % len(COULEURS_PAR_DEFAUT)]

# Rend couleur_categorie() utilisable dans tous les templates.
@app.context_processor
def outils_templates():
    return {"couleur_categorie": couleur_categorie}

# ================================================================
# 4) ADMIN : AFFICHER ET GÉRER LES RÉFÉRENTIELS
# Cette page charge les matières et les catégories depuis la base.
@app.route("/admin/referentiels")
@role_required("admin")
def referentiels():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM matiere ORDER BY nom")
            matieres = cur.fetchall()

            for m in matieres:
                cur.execute(
                    "SELECT niveau FROM matiere_niveau WHERE id_matiere = %s",
                    (m["id_matiere"],)
                )
                m["niveaux"] = [row["niveau"] for row in cur.fetchall()]

            cur.execute("SELECT * FROM categorie ORDER BY nom")
            categories = cur.fetchall()

    finally:
        conn.close()

    return render_template(
        "admin_referentiels.html",
        matieres=matieres,
        categories=categories
    )

# Chaque opération d’ajout/modification/suppression est envoyée en POST.
# Le rôle admin est obligatoire pour toutes ces routes.
# ---------- Matières ----------
# Lire les champs du formulaire puis ajouter une matière si les champs sont remplis.
@app.route("/admin/matiere/ajouter", methods=["POST"])
@role_required("admin")
def matiere_ajouter():
    nom = request.form.get("nom", "").strip()
    niveaux = request.form.getlist("niveaux")

    niveaux_valides = ["1ère année", "2ème année", "3ème année"]

    if not nom:
        flash("Le nom de la matière est obligatoire.", "danger")
        return redirect(url_for("referentiels"))

    if not niveaux:
        flash("Sélectionnez au moins un niveau.", "danger")
        return redirect(url_for("referentiels"))

    if any(n not in niveaux_valides for n in niveaux):
        flash("Un niveau sélectionné est invalide.", "danger")
        return redirect(url_for("referentiels"))

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id_matiere FROM matiere WHERE LOWER(nom) = LOWER(%s)",
                (nom,)
            )
            if cur.fetchone():
                flash("Cette matière existe déjà.", "danger")
                return redirect(url_for("referentiels"))

            cur.execute(
                "INSERT INTO matiere (nom) VALUES (%s)",
                (nom,)
            )
            id_matiere = cur.lastrowid

            for niveau in niveaux:
                cur.execute(
                    "INSERT INTO matiere_niveau (id_matiere, niveau) VALUES (%s, %s)",
                    (id_matiere, niveau)
                )

        conn.commit()
        flash("Matière ajoutée avec succès.", "success")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return redirect(url_for("referentiels"))

# `<int:id>` est l’identifiant de la matière à modifier, transmis dans l’URL.
@app.route("/admin/matiere/<int:id>/modifier", methods=["POST"])
@role_required("admin")
def matiere_modifier(id):
    nom = request.form.get("nom", "").strip()
    niveaux = request.form.getlist("niveaux")

    niveaux_valides = ["1ère année", "2ème année", "3ème année"]

    if not nom:
        flash("Le nom de la matière est obligatoire.", "danger")
        return redirect(url_for("referentiels"))

    if not niveaux:
        flash("Sélectionnez au moins un niveau.", "danger")
        return redirect(url_for("referentiels"))

    if any(n not in niveaux_valides for n in niveaux):
        flash("Un niveau sélectionné est invalide.", "danger")
        return redirect(url_for("referentiels"))

    conn = get_db()
    try:
        with conn.cursor() as cur:
            # Vérifier que la matière existe
            cur.execute(
                "SELECT id_matiere FROM matiere WHERE id_matiere = %s",
                (id,)
            )
            if not cur.fetchone():
                flash("Matière introuvable.", "danger")
                return redirect(url_for("referentiels"))

            # Modifier le nom
            cur.execute(
                "UPDATE matiere SET nom = %s WHERE id_matiere = %s",
                (nom, id)
            )

            # Remplacer les anciens niveaux par les nouveaux
            cur.execute(
                "DELETE FROM matiere_niveau WHERE id_matiere = %s",
                (id,)
            )

            for niveau in niveaux:
                cur.execute(
                    """
                    INSERT INTO matiere_niveau (id_matiere, niveau)
                    VALUES (%s, %s)
                    """,
                    (id, niveau)
                )

        conn.commit()
        flash("Matière modifiée avec succès.", "success")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return redirect(url_for("referentiels"))

# Supprimer une matière : refusée si des ressources l'utilisent.
# Les liens avec les niveaux (matiere_niveau) sont supprimés en même temps.
@app.route("/admin/matiere/<int:id>/supprimer", methods=["POST"])
@role_required("admin")
def matiere_supprimer(id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n FROM ressource WHERE id_matiere = %s", (id,)
            )
            if cur.fetchone()["n"] > 0:
                flash("Impossible de supprimer : des ressources utilisent cette matière.", "danger")
                return redirect(url_for("referentiels"))

            cur.execute("DELETE FROM matiere_niveau WHERE id_matiere = %s", (id,))
            cur.execute("DELETE FROM matiere WHERE id_matiere = %s", (id,))
        conn.commit()
        flash("Matière supprimée.", "success")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return redirect(url_for("referentiels"))

# Même principe que pour les matières, mais pour la table categorie.
# ---------- Catégories ----------
# Ajouter une nouvelle catégorie à partir du formulaire administrateur.
@app.route("/admin/categorie/ajouter", methods=["POST"])
@role_required("admin")
def categorie_ajouter():
    nom = request.form["nom"].strip()
    if not nom:
        flash("Le nom est obligatoire.", "danger")
    else:
        run_write("INSERT INTO categorie (nom) VALUES (%s)", (nom,))
        flash("Catégorie ajoutée.", "success")
    return redirect(url_for("referentiels"))

# Modifier le nom de la catégorie dont l’identifiant est passé dans l’URL.
@app.route("/admin/categorie/<int:id>/modifier", methods=["POST"])
@role_required("admin")
def categorie_modifier(id):
    nom = request.form["nom"].strip()
    if not nom:
        flash("Le nom est obligatoire.", "danger")
    else:
        run_write("UPDATE categorie SET nom=%s WHERE id_categorie=%s", (nom, id))
        flash("Catégorie modifiée.", "success")
    return redirect(url_for("referentiels"))

# Supprimer une catégorie si aucune ressource ne dépend encore d’elle.
@app.route("/admin/categorie/<int:id>/supprimer", methods=["POST"])
@role_required("admin")
def categorie_supprimer(id):
    if run_write("DELETE FROM categorie WHERE id_categorie=%s", (id,)):
        flash("Catégorie supprimée.", "success")
    else:
        flash("Impossible de supprimer : des ressources utilisent cette catégorie.", "danger")
    return redirect(url_for("referentiels"))


ALLOWED_EXTENSIONS = {"pdf", "docx", "pptx", "doc", "ppt", "xlsx", "txt","ipynb"}

# Vérifier l’extension du nom de fichier (PDF, DOCX, PPTX, etc.)
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# Enregistrer le fichier dans UPLOAD_FOLDER sous un nom unique.
# Le nom unique évite que deux fichiers portant le même nom se remplacent.
def save_upload(fichier):
    """Enregistre le fichier sous un nom unique. Renvoie (nom_stocké, extension, taille)."""
    ext = fichier.filename.rsplit(".", 1)[1].lower()
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], stored)
    fichier.save(path)
    return stored, ext, os.path.getsize(path)

#Supprimer physiquement un fichier du dossier de téléversement s’il existe.
def delete_file(stored):
    path = os.path.join(app.config["UPLOAD_FOLDER"], stored)
    if os.path.exists(path):
        os.remove(path)

# Récupérer les listes nécessaires aux menus déroulants du formulaire ressource.
# Chaque matière contient une chaîne `niveaux` (ex. "1ère année, 2ème année").
def get_referentiels():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    m.id_matiere,
                    m.nom,
                    GROUP_CONCAT(mn.niveau ORDER BY mn.niveau SEPARATOR ', ') AS niveaux
                FROM matiere m
                LEFT JOIN matiere_niveau mn
                    ON m.id_matiere = mn.id_matiere
                GROUP BY m.id_matiere, m.nom
                ORDER BY m.nom
            """)
            matieres = cur.fetchall()

            cur.execute("SELECT * FROM categorie ORDER BY nom")
            categories = cur.fetchall()

    finally:
        conn.close()

    return matieres, categories

# Chercher une ressource par son identifiant. Renvoie une ligne ou None.
def get_ressource(id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ressource WHERE id_ressource = %s", (id,))
            return cur.fetchone()
    finally:
        conn.close()

# Lire et valider les champs texte et les identifiants envoyés par le formulaire.
# La fonction renvoie les valeurs saisies ainsi qu’une liste d’erreurs éventuelles.
def lire_formulaire(matieres, categories):
    titre = request.form.get("titre", "").strip()
    description = request.form.get("description", "").strip()
    id_matiere = request.form.get("id_matiere", "")
    id_categorie = request.form.get("id_categorie", "")
    niveau = request.form.get("niveau", "").strip()
    diplome = request.form.get("diplome", "").strip()
    nouvelle_matiere = request.form.get("nouvelle_matiere", "").strip()

    erreurs = []

    if not titre:
        erreurs.append("Le titre est obligatoire.")

    niveaux_valides = ["1ère année", "2ème année", "3ème année"]
    diplomes_valides = ["GT", "IDSD", "GII", "GEC"]

    if niveau not in niveaux_valides:
        erreurs.append("Niveau invalide.")

    if diplome not in diplomes_valides:
        erreurs.append("Diplôme invalide.")

    if not nouvelle_matiere:
        if id_matiere not in {str(m["id_matiere"]) for m in matieres}:
            erreurs.append("Matière invalide.")

    if id_categorie not in {str(c["id_categorie"]) for c in categories}:
        erreurs.append("Catégorie invalide.")

    return titre, description, id_matiere, id_categorie, niveau, diplome, nouvelle_matiere, erreurs

# Crée la matière si elle n'existe pas (comparaison sans tenir compte des majuscules),
# puis l'associe au niveau choisi dans matiere_niveau (sans doublon).
# Utilise le curseur de la transaction en cours. Renvoie l'id de la matière.
def get_ou_creer_matiere(cur, nom, niveau):
    cur.execute(
        "SELECT id_matiere FROM matiere WHERE LOWER(nom) = LOWER(%s)",
        (nom,)
    )
    resultat = cur.fetchone()

    if resultat:
        id_matiere = resultat["id_matiere"]
    else:
        cur.execute("INSERT INTO matiere (nom) VALUES (%s)", (nom,))
        id_matiere = cur.lastrowid

    cur.execute(
        "INSERT IGNORE INTO matiere_niveau (id_matiere, niveau) VALUES (%s, %s)",
        (id_matiere, niveau)
    )
    return id_matiere

# ================================================================
# 6) PUBLIER UNE NOUVELLE RESSOURCE
# Autorisé ici aux étudiants, professeurs et administrateurs.
# GET affiche le formulaire ; POST traite les données et le fichier envoyé.
@app.route("/ajouter", methods=["GET", "POST"])
@role_required("etudiant", "professeur", "admin")
def ajouter():
    matieres, categories = get_referentiels()

    if request.method == "POST":
        titre, description, id_matiere, id_categorie, niveau, diplome, nouvelle_matiere, erreurs = lire_formulaire(
            matieres, categories
        )

        fichier = request.files.get("fichier")
        # Visibilité choisie dans le formulaire : par défaut la ressource est publiée
        statut = request.form.get("statut", "publie")
        if statut not in ("publie", "masque"):
            statut = "publie"
        if not fichier or not fichier.filename:
            erreurs.append("Veuillez choisir un fichier.")
        elif not allowed_file(fichier.filename):
            erreurs.append("Format non autorisé (PDF, DOCX, PPTX, DOC, PPT, XLSX, TXT, IPYNB).")

        if erreurs:
            for e in erreurs:
                flash(e, "danger")

            form = {
                "titre": titre,
                "description": description,
                "id_matiere": id_matiere,
                "id_categorie": id_categorie,
                "niveau": niveau,
                "diplome": diplome,
                "statut": statut
            }

            return render_template(
                "ressource_form.html",
                ressource=form,
                edition=False,
                matieres=matieres,
                categories=categories
            )

        conn = get_db()
        stored = None

        try:
            with conn.cursor() as cur:

                # Nouvelle matière : création + association au niveau choisi
                if nouvelle_matiere:
                    id_matiere = get_ou_creer_matiere(cur, nouvelle_matiere, niveau)

                stored, ext, taille = save_upload(fichier)

                cur.execute(
                    """
                    INSERT INTO ressource
                    (titre, description, nom_fichier, format, taille,
                     id_auteur, id_matiere, id_categorie, niveau, diplome, statut)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        titre, description, stored, ext, taille,
                        current_user.id, id_matiere, id_categorie,
                        niveau, diplome, statut
                    )
                )

            conn.commit()

        except Exception:
            conn.rollback()
            if stored:
                delete_file(stored)
            raise

        finally:
            conn.close()

        flash("Ressource publiée.", "success")
        return redirect(url_for("mes_publications"))

    return render_template(
        "ressource_form.html",
        ressource=None,
        edition=False,
        matieres=matieres,
        categories=categories
    )

# Modifier une ressource existante : seul son auteur ou un admin peut le faire.
@app.route("/modifier/<int:id>", methods=["GET", "POST"])
@login_required
def modifier(id):
    ressource = get_ressource(id)
    if not ressource:
        abort(404)
    if current_user.role != "admin" and ressource["id_auteur"] != current_user.id:
        abort(403)

    matieres, categories = get_referentiels()

    if request.method == "POST":
        titre, description, id_matiere, id_categorie, niveau, diplome, nouvelle_matiere, erreurs = lire_formulaire(
            matieres, categories
        )

        fichier = request.files.get("fichier")
        # Visibilité choisie dans le formulaire : par défaut la ressource est publiée
        statut = request.form.get("statut", "publie")
        if statut not in ("publie", "masque"):
            statut = "publie"
        nouveau = bool(fichier and fichier.filename)
        if nouveau and not allowed_file(fichier.filename):
            erreurs.append("Format non autorisé (PDF, DOCX, PPTX, DOC, PPT, XLSX, TXT, IPYNB).")

        if erreurs:
            for e in erreurs:
                flash(e, "danger")

            form = {
                "titre": titre,
                "description": description,
                "id_matiere": id_matiere,
                "id_categorie": id_categorie,
                "niveau": niveau,
                "diplome": diplome,                
                "nom_fichier": ressource["nom_fichier"],
                "statut": statut
            }
            return render_template(
                "ressource_form.html",
                ressource=form,
                edition=True,
                matieres=matieres,
                categories=categories
            )

        conn = get_db()
        stored = None

        try:
            with conn.cursor() as cur:

                # Nouvelle matière : création + association au niveau choisi
                if nouvelle_matiere:
                    id_matiere = get_ou_creer_matiere(cur, nouvelle_matiere, niveau)

                # Avec un nouveau fichier : on met aussi à jour le fichier, son format et sa taille
                if nouveau:
                    stored, ext, taille = save_upload(fichier)
                    cur.execute(
                        "UPDATE ressource SET titre=%s, description=%s, id_matiere=%s, "
                        "id_categorie=%s, niveau=%s, diplome=%s, statut=%s, "
                        "nom_fichier=%s, format=%s, taille=%s "
                        "WHERE id_ressource=%s",
                        (titre, description, id_matiere, id_categorie, niveau, diplome, statut,
                         stored, ext, taille, id),
                    )
                # Sans nouveau fichier : on garde l'ancien
                else:
                    cur.execute(
                        "UPDATE ressource SET titre=%s, description=%s, id_matiere=%s, "
                        "id_categorie=%s, niveau=%s, diplome=%s, statut=%s "
                        "WHERE id_ressource=%s",
                        (titre, description, id_matiere, id_categorie, niveau, diplome, statut, id),
                    )
            conn.commit()

        except Exception:
            conn.rollback()
            if stored:
                delete_file(stored)
            raise

        finally:
            conn.close()

        if nouveau:
            delete_file(ressource["nom_fichier"])
        flash("Ressource modifiée.", "success")
        return redirect(url_for("mes_publications"))

    return render_template("ressource_form.html", ressource=ressource, edition=True,
                           matieres=matieres, categories=categories)

# Supprimer une ressource : l’auteur ou un administrateur est autorisé.
@app.route("/supprimer/<int:id>", methods=["POST"])
@login_required
def supprimer(id):
    ressource = get_ressource(id)
    if not ressource:
        abort(404)
    if current_user.role != "admin" and ressource["id_auteur"] != current_user.id:
        abort(403)

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ressource WHERE id_ressource = %s", (id,))
        conn.commit()
    finally:
        conn.close()
    delete_file(ressource["nom_fichier"])
    flash("Ressource supprimée.", "success")
    retour = request.referrer
    if not retour or "/ressource/" in retour:
        retour = url_for("mes_publications")
    return redirect(retour)

# Afficher uniquement les ressources publiées par l’utilisateur connecté
# (r.* contient déjà niveau et diplome)
@app.route("/mes-publications")
@login_required
def mes_publications():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.*, m.nom AS matiere, c.nom AS categorie "
                "FROM ressource r "
                "JOIN matiere m ON r.id_matiere = m.id_matiere "
                "JOIN categorie c ON r.id_categorie = c.id_categorie "
                "WHERE r.id_auteur = %s ORDER BY r.date_publication DESC",
                (current_user.id,),
            )
            ressources = cur.fetchall()
    finally:
        conn.close()
    return render_template("mes_publications.html", ressources=ressources)

# Erreur HTTP 413 : le fichier envoyé dépasse la taille maximale configurée
@app.errorhandler(413)
def fichier_trop_gros(e):
    flash("Fichier trop volumineux (10 Mo maximum).", "danger")
    return redirect(url_for("mes_publications"))

# 7) CONSULTER LE DÉTAIL ET TÉLÉCHARGER UNE RESSOURCE
# Cette requête récupère aussi les noms de matière, catégorie et auteur.
# Le niveau et le diplôme viennent de r.* (colonnes de la table ressource).
def get_ressource_detail(id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT r.*, m.nom AS matiere, c.nom AS categorie, "
                "u.nom AS auteur_nom, u.prenom AS auteur_prenom "
                "FROM ressource r "
                "JOIN matiere m ON r.id_matiere = m.id_matiere "
                "JOIN categorie c ON r.id_categorie = c.id_categorie "
                "JOIN utilisateur u ON r.id_auteur = u.id_utilisateur "
                "WHERE r.id_ressource = %s",
                (id,),
            )
            return cur.fetchone()
    finally:
        conn.close()

# Une ressource publiée est visible. Une ressource masquée est visible
# uniquement par son auteur ou par l’administrateur.
def peut_voir(ressource):
    """Une ressource masquée n'est visible que par son auteur et l'admin."""
    if ressource["statut"] == "publie":
        return True
    return current_user.role == "admin" or ressource["id_auteur"] == current_user.id

# Page de détail d’une ressource. L’identifiant est dans l’adresse URL.
# Les vues ne sont plus comptées ici mais au clic sur le bouton « Voir » (voir plus bas).
@app.route("/ressource/<int:id>")
@login_required
def detail(id):
    ressource = get_ressource_detail(id)
    if not ressource or not peut_voir(ressource):
        abort(404)
    return render_template("detail.html", r=ressource)

# Télécharger le fichier associé à la ressource après vérification des droits.
@app.route("/telecharger/<int:id>")
@login_required
def telecharger(id):
    ressource = get_ressource_detail(id)
    if not ressource or not peut_voir(ressource):
        abort(404)

    chemin = os.path.join(app.config["UPLOAD_FOLDER"], ressource["nom_fichier"])
    if not os.path.exists(chemin):
        flash("Le fichier est introuvable sur le serveur.", "danger")
        return redirect(url_for("detail", id=id))

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE ressource SET nb_telechargements = nb_telechargements + 1 "
                "WHERE id_ressource = %s", (id,))
        conn.commit()
    finally:
        conn.close()

    nom = secure_filename(ressource["titre"]) or "ressource"
    return send_from_directory(
        app.config["UPLOAD_FOLDER"], ressource["nom_fichier"],
        as_attachment=True, download_name=f"{nom}.{ressource['format']}",
    )

# Formats que le navigateur peut afficher directement (les autres se téléchargent seulement)
FORMATS_VISUALISABLES = {"pdf", "txt", "ipynb"}

# Afficher le fichier dans le navigateur sans le télécharger.
# Chaque ouverture augmente le compteur de vues.
@app.route("/voir/<int:id>")
@login_required
def voir(id):
    ressource = get_ressource_detail(id)
    # 404 si la ressource n'existe pas, est masquée pour cet utilisateur
    # ou si son format ne peut pas être affiché
    if (not ressource or not peut_voir(ressource)
            or ressource["format"] not in FORMATS_VISUALISABLES):
        abort(404)

    chemin = os.path.join(app.config["UPLOAD_FOLDER"], ressource["nom_fichier"])
    if not os.path.exists(chemin):
        flash("Le fichier est introuvable sur le serveur.", "danger")
        return redirect(url_for("detail", id=id))

    # Compter la vue
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE ressource SET nb_vues = nb_vues + 1 "
                        "WHERE id_ressource = %s", (id,))
        conn.commit()
    finally:
        conn.close()

    # as_attachment=False : le navigateur ouvre le fichier au lieu de l'enregistrer
    mimetype = "application/pdf" if ressource["format"] == "pdf" else "text/plain"
    return send_from_directory(
        app.config["UPLOAD_FOLDER"], ressource["nom_fichier"],
        as_attachment=False, mimetype=mimetype,
    )


# Afficher une réponse 404 lorsque la page ou la ressource n’existe pas.
@app.errorhandler(404)
def introuvable(e):
    return "Page ou ressource introuvable (404).", 404

# ================================================================
# 8) FAVORIS, SIGNALEMENTS ET ADMINISTRATION DES COMPTES
# ---------- Favoris ----------
# Ajoute la ressource aux favoris de l'utilisateur, ou l'en retire si elle y est déjà.
@app.route("/favori/<int:id>", methods=["POST"])
@login_required
def toggle_favori(id):
    ressource = get_ressource(id)
    # Une ressource masquée ne peut pas être mise en favori par un autre utilisateur
    if not ressource or not peut_voir(ressource):
        abort(404)
    deja = run_read("SELECT 1 AS x FROM favori WHERE id_utilisateur = %s AND id_ressource = %s",
                    (current_user.id, id), one=True)
    if deja:
        run_write("DELETE FROM favori WHERE id_utilisateur = %s AND id_ressource = %s",
                  (current_user.id, id))
    else:
        run_write("INSERT INTO favori (id_utilisateur, id_ressource) VALUES (%s, %s)",
                  (current_user.id, id))
    return redirect(request.referrer or url_for("espace"))

# ---------- Signalements ----------
# Enregistre le signalement d'une ressource avec son motif.
@app.route("/signaler/<int:id>", methods=["POST"])
@login_required
def signaler(id):
    ressource = get_ressource(id)
    # Même contrôle que pour les favoris : pas de signalement sur une ressource masquée
    if not ressource or not peut_voir(ressource):
        abort(404)
    motif = request.form.get("motif", "").strip()
    details = request.form.get("details", "").strip()
    if not motif:
        flash("Choisissez un motif.", "warning")
    else:
        run_write("INSERT INTO signalement (id_ressource, id_utilisateur, motif, details) "
                  "VALUES (%s, %s, %s, %s)", (id, current_user.id, motif, details))
        flash("Signalement envoyé, merci.", "success")
    return redirect(request.referrer or url_for("espace"))

# L'admin supprime la ressource signalée, ou ignore le signalement.
@app.route("/admin/signalement/<int:id>/traiter", methods=["POST"])
@role_required("admin")
def traiter_signalement(id):
    s = run_read("SELECT id_ressource FROM signalement WHERE id_signalement = %s", (id,), one=True)
    if not s:
        abort(404)
    if request.form.get("action") == "supprimer":
        ressource = get_ressource(s["id_ressource"])
        if ressource:
            run_write("DELETE FROM ressource WHERE id_ressource = %s", (ressource["id_ressource"],))
            delete_file(ressource["nom_fichier"])
        flash("Ressource supprimée.", "success")
    else:
        run_write("UPDATE signalement SET traite = 1 WHERE id_signalement = %s", (id,))
        flash("Signalement ignoré.", "info")
    return redirect(url_for("espace_admin"))

# ---------- Comptes et rôles ----------
# L'admin change le rôle d'un autre utilisateur.
@app.route("/admin/role/<int:id>", methods=["POST"])
@role_required("admin")
def changer_role(id):
    role = request.form.get("role")
    if role in ("etudiant", "professeur", "admin") and id != current_user.id:
        run_write("UPDATE utilisateur SET role = %s WHERE id_utilisateur = %s", (role, id))
        flash("Rôle modifié.", "success")
    return redirect(url_for("espace_admin"))

# L'admin bloque ou réactive le compte d'un autre utilisateur.
@app.route("/admin/compte/<int:id>/basculer", methods=["POST"])
@role_required("admin")
def basculer_compte(id):
    if id != current_user.id:
        run_write("UPDATE utilisateur SET statut = IF(statut = 'actif', 'bloque', 'actif') "
                  "WHERE id_utilisateur = %s", (id,))
        flash("Statut du compte modifié.", "success")
    return redirect(url_for("espace_admin"))

# ================================================================
# 9) PROFIL UTILISATEUR
# Chaque utilisateur connecté peut modifier ses informations personnelles
# et son mot de passe. Le rôle et le statut du compte ne se changent pas ici.
# La page contient deux formulaires, repérés par le champ caché "action".
@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    if request.method == "POST":
        action = request.form.get("action")

        # ---- Formulaire 1 : informations personnelles ----
        if action == "infos":
            nom = request.form.get("nom", "").strip()
            prenom = request.form.get("prenom", "").strip()
            email = request.form.get("email", "").strip().lower()

            if not nom or not prenom or not email:
                flash("Tous les champs sont obligatoires.", "danger")
            elif "@" not in email:
                flash("Adresse email invalide.", "danger")
            else:
                # L'email doit rester unique : on ignore le compte de l'utilisateur lui-même
                deja = run_read(
                    "SELECT 1 AS x FROM utilisateur WHERE email = %s AND id_utilisateur <> %s",
                    (email, current_user.id), one=True)
                if deja:
                    flash("Cet email est déjà utilisé par un autre compte.", "danger")
                elif run_write(
                        "UPDATE utilisateur SET nom = %s, prenom = %s, email = %s "
                        "WHERE id_utilisateur = %s",
                        (nom, prenom, email, current_user.id)):
                    flash("Informations mises à jour.", "success")
                else:
                    flash("Impossible de modifier le profil.", "danger")

        # ---- Formulaire 2 : changement de mot de passe ----
        elif action == "mot_de_passe":
            ancien = request.form.get("ancien", "")
            nouveau = request.form.get("nouveau", "")
            confirmation = request.form.get("confirmation", "")

            # On relit le mot de passe haché dans la base pour vérifier l'ancien
            row = run_read("SELECT mot_de_passe FROM utilisateur WHERE id_utilisateur = %s",
                           (current_user.id,), one=True)

            if not row or not check_password_hash(row["mot_de_passe"], ancien):
                flash("L'ancien mot de passe est incorrect.", "danger")
            elif len(nouveau) < 8:
                flash("Le nouveau mot de passe doit contenir au moins 8 caractères.", "danger")
            elif nouveau != confirmation:
                flash("La confirmation ne correspond pas au nouveau mot de passe.", "danger")
            else:
                # Comme à l'inscription : on stocke uniquement le mot de passe haché
                run_write("UPDATE utilisateur SET mot_de_passe = %s WHERE id_utilisateur = %s",
                          (generate_password_hash(nouveau), current_user.id))
                flash("Mot de passe modifié.", "success")

        return redirect(url_for("profil"))

    return render_template("profil.html")

@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat():
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()[:300]
    if not message:
        return jsonify({"reponse": "Écris-moi une question.", "ressources": [], "sujet_ia": None})
    res = repondre(message, current_user.id)
    return jsonify({
        "reponse": res["reponse"],
        "sujet_ia": res.get("sujet_ia"),
        "ressources": [
            {"titre": r["titre"], "matiere": r["matiere"], "categorie": r["categorie"],
             "niveau": r.get("niveau", ""), "url": url_for("detail", id=r["id_ressource"])}
            for r in res["ressources"]
        ],
    })

@app.route("/ia")
@login_required
def ia_page():
    return render_template("ia.html", sujet=request.args.get("sujet", "")[:100])


@app.route("/api/ia/cours", methods=["POST"])
@login_required
def api_ia_cours():
    data = request.get_json(silent=True) or {}
    try:
        cours = creer_cours(data.get("sujet"), data.get("niveau"), current_user.id)
        return jsonify({"cours": cours})
    except IAErreur as e:
        return jsonify({"erreur": str(e)}), 400


@app.route("/api/ia/qcm", methods=["POST"])
@login_required
def api_ia_qcm():
    data = request.get_json(silent=True) or {}
    try:
        qcm = creer_qcm(data.get("cours"), data.get("nombre", 5), current_user.id)
        return jsonify({"qcm": qcm})
    except IAErreur as e:
        return jsonify({"erreur": str(e)}), 400


@app.route("/api/ia/question", methods=["POST"])
@login_required
def api_ia_question():
    data = request.get_json(silent=True) or {}
    try:
        rep = repondre_question(data.get("cours"), data.get("question"), current_user.id)
        return jsonify({"reponse": rep})
    except IAErreur as e:
        return jsonify({"erreur": str(e)}), 400

@app.route("/api/ia/resume", methods=["POST"])
@login_required
def api_ia_resume():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"resume": resumer_cours(data.get("cours"), current_user.id)})
    except IAErreur as e:
        return jsonify({"erreur": str(e)}), 400

# Point de démarrage : ce bloc s’exécute quand on lance `python app.py`.
# debug=True active le mode développement (à désactiver en production).
if __name__ == "__main__":
    app.run(debug=True)
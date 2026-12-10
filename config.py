class Config:
    SECRET_KEY = "change-moi-plus-tard"       #	Clé secrète utilisée pour sécuriser les sessions.
    MAX_CONTENT_LENGTH = 15 * 1024 * 1024  # 15 Mo max par fichier
    UPLOAD_FOLDER = "static/uploads"      # Dossier où les fichiers téléchargés seront stockés.  

    DB_HOST = "localhost"    # Adresse du serveur de base de données/MYSQL
    DB_USER = "root"         # Nom d'utilisateur pour se connecter à la base de données.
    import os
    DB_PASSWORD = os.getenv("DB_PASSWORD")
    DB_NAME = "studyshare"    # Nom de la base de données.


#CONFIG:centralise tous les paramètres nécessaires au fonctionnement de l'app.
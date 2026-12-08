## StudyShare
Plateforme web collaborative de partage de ressources pédagogiques (cours, TD, TP, examens, résumés, corrigés).


**Auteurs :** Amri Maha, Boukadida Mariem

## Fonctionnalités

- Inscription, connexion, trois rôles : étudiant, professeur, administrateur
- Publication, modification et suppression de ressources (PDF, DOCX, PPTX, DOC, PPT, XLSX, TXT, IPYNB, 10 Mo max)
- Recherche par mot-clé et filtres (matière, niveau, diplôme, type), pagination
- Téléchargement, favoris, signalement
- Administration : comptes, rôles, catégories, matières, signalements, statistiques (Chart.js)

## Technologies

Python, Flask, Flask-Login, MySQL (PyMySQL), HTML, CSS, Bootstrap, JavaScript, Chart.js.
## Rôles et droits

| Droit                         | Étudiant  | Professeur | Administrateur |
|-------------------------------|---------- |------------|----------------|
| Consulter et télécharger      | Oui       | Oui        | Oui            |
| Publier une ressource         | Oui       | Oui        | Oui            |
| Modifier ou supprimer         |Les siennes| Les siennes| Toutes         |
| Favoris et signalement        | Oui       | Oui        | Oui            |
| Gérer comptes et référentiels | Non       | Non        | Oui            |
| Traiter les signalements      | Non       | Non        | Oui            |
| Statistiques globales         | Non       | Non        | Oui            |

Un accès non autorisé renvoie l'erreur 403. Une ressource masquée n'est visible que par son auteur et l'administrateur (404 sinon).

## Base de données

Sept tables : `utilisateur`, `matiere`, `matiere_niveau`, `categorie`, `ressource`, `favori`, `signalement`.

- Un utilisateur publie plusieurs ressources.
- Chaque ressource a une matière et une catégorie.
- `matiere_niveau` relie une matière à plusieurs niveaux (relation n-n).
- `favori` et `signalement` relient un utilisateur à une ressource.

La structure complète est dans `database.sql`.

## Sécurité

- Mots de passe hachés avant stockage
- Contrôle du rôle sur chaque page sensible
- Requêtes SQL paramétrées contre l'injection
- Téléversement contrôlé : extensions autorisées, 10 Mo maximum, noms de fichiers uniques
- Accès aux ressources masquées limité à l'auteur et à l'administrateur

## Formats acceptés

PDF, DOCX, PPTX, DOC, PPT, XLSX, TXT, IPYNB. Taille maximale : 15 Mo.




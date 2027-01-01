# JN-ADMIN-TRACKING-ANALYTICS-054

## Périmètre

Cette correction s’applique au Backend Tracking isolé déjà utilisé pour 053.
Elle réutilise migration043.sql et rollback043.sql. Aucun endpoint, compte
réel, service Render ou nouvelle base persistante n’est ajouté.

## Restauration contrôlée

restore_analytics043.py vérifie la base attendue
honoua_tracking_mvp_postgres, exige TRACKING_ANALYTICS_PEPPER en variable
privée et applique le fichier migration043.sql existant. La valeur de la
variable n’est jamais retournée ni journalisée. La table
tracking_analytics_043.events, ses index et la fonction de purge sont ensuite
vérifiés.

## Lecture qualifiée

Le test 054 couvre les agrégations par jour, semaine et mois, les filtres par
source, appareil et rôle, les sessions, le détail d’une session, les erreurs,
les abandons, les exports CSV/XLSX et l’état vide.

Un seul compte partenaire fictif store est créé dans la transaction de test.
Un compte Directeur JN fictif sert à la lecture. Le partenaire reçoit 403 sur
les lectures et exports. Une ligne synthétique d’une autre organisation est
insérée directement pour vérifier l’isolation sans créer un second partenaire.

## Données et limites

Tous les comptes, événements et identifiants sont temporaires et synthétiques.
La qualification est locale et isolée. Aucun accès à la base Tracking distante,
à Render, à M9 ou à A07 n’a été réalisé. La recette Render reste à exécuter
ultérieurement par l’agent autorisé.

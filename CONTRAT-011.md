# Honoua Tracking • Rôle de session • 011
Base /tracking/phase1. Aucun champ de rôle à transmettre depuis le navigateur.

- POST /sessions avec account_id et password uniquement. La réponse 201 conserve token et expires_in (3600 secondes) et ajoute role à la racine.
- GET /me avec Authorization Bearer. La réponse 200 contient id, display_name, role et permissions. Utiliser cette réponse pour actualiser le profil et l’affichage. Les deux réponses portent Cache-Control no-store.
- Valeurs exactes de role : producer, transformer, wholesaler, store, restaurateur, director_jn. La direction JN dispose uniquement de tracking.read dans son périmètre. Aucun changement de la matrice serveur.
- 401 pour identifiants invalides ou session absente, expirée ou révoquée. Revenir à la connexion. 403 pour accès interdit, rattachement incohérent ou tentative de forcer le rôle via le paramètre role ou les en-têtes Role, X-Role, X-User-Role, X-Honoua-Role. X-Partner-Id est également refusé. Un champ JSON role supplémentaire à la connexion provoque 422 conformément au modèle strict existant. Ne pas renvoyer le rôle pour autoriser une action.
- Le serveur relit le compte associé à la session. Si role manque à la connexion sur une ancienne version, interroger /me avant d’afficher un espace. En l’absence de rôle reconnu, ne sélectionner aucun profil par défaut.

## Rejeu et retour arrière
Dans un environnement virtuel Linux Python 3.12 non root, installer requirements-008q.txt puis lancer python test011.py sans optimisation. Cluster local temporaire sur boucle locale. Ne pas exécuter sur un service actif.
Après accord du QG, annuler le commit 011 par git revert sur la branche d’intégration ou restaurer la révision applicative précédente. Pour une base 008W, révision 96a0547e858f71d6a012caa33864d8c415190f90. Garder la commande de démarrage validée et les variables de récupération désactivées. Aucun retour arrière SQL. Vérifier la connexion, /me et les refus 401/403. Les sessions existantes ne sont pas supprimées.

# Rapport JN-TRACKING-M9-BE-COLLECTE-056

Date de qualification : 1er janvier 2027, Europe/Paris
Décision : PASS isolé

## Résultats

Le Backend Tracking accepte les événements des trois surfaces avec une liste
d’origines explicite. Les événements publics restent sans authentification,
alors que les événements authentifiés reçoivent le rôle et l’organisation de
la session serveur.

Contrôles PASS :

- trois Origins et surfaces distinctes ;
- événements publics et authentifiés ;
- pseudonymes, idempotence et rejeu ;
- agrégations et filtres page, source, appareil et parcours ;
- sessions, erreurs, abandons, CSV et XLSX ;
- payloads invalides et parcours administration refusés ;
- partenaire fictif en 403 et routes d’administration protégées ;
- rollback 056 puis réapplication sans perte de lignes.

## Exécution

Commande :

    PYTHONPATH=<dépendances isolées> python -u test056.py

Le test a utilisé PostgreSQL 16.2 sur boucle locale et des données
synthétiques. Les données ont été détruites à la fin de la recette. Aucun
secret, mot de passe, jeton, User-Agent brut, adresse IP ou donnée réelle ne
figure dans les preuves.

## Limites

La recette d’un navigateur vierge sur app.honoua.com et les deux Frontends JN
reste à effectuer par Render. Aucun déploiement, accès distant ou modification
de M9, A07 ou d’un Frontend n’a été réalisé.

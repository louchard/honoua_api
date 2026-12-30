# JN-ADMIN-TRACKING-JN-ASSERTION-047 | Rapport

## Décision

**PASS sous réserve de l’émission réelle par le fournisseur de login JN.** Le Backend 047 impose maintenant un émetteur configuré et vérifie strictement l’assertion avant toute lecture Tracking. Le dépôt accessible ne contient pas le service fournisseur JN/M9 ; aucune connexion M9 réelle n’a été exécutée et aucune configuration Render n’a été modifiée.

## Correctif

- conservation de l’en-tête `Authorization` et de la session `director_jn` existante ;
- exigence du claim `iss` correspondant exactement à `TRACKING_JN_BRIDGE_ISSUER` ;
- contrôle HMAC-SHA256, header, audience, rôle, permission, scope, `iat`, `exp` et `jti` ;
- refus des assertions absentes, expirées, falsifiées, sans permission ou d’un autre émetteur ;
- refus des partenaires et des anonymes ;
- aucune création de compte, migration ou modification des événements pseudonymisés.

## Vérifications exécutées

Sur PostgreSQL isolé 16.2 jetable :

- `test047.py` : 6 groupes PASS (session existante, assertion valide via `Authorization`, issuer/expiration/signature/rôle/permission, partenaires/anonymes, filtres/sessions/détail/CSV/XLSX, isolation et pseudonymisation) ;
- `test046.py` : non-régression du pont précédent, PASS ;
- `test043.py` : 42 requêtes HTTP, 6 groupes PASS (`200:13, 201:17, 401:1, 403:4, 404:2, 409:1, 422:4`).

Les tests génèrent une clé et un émetteur synthétiques en mémoire ; aucun secret n’est livré.

## Non exécuté / limite

La connexion réelle du Directeur JN et l’émission par le fournisseur M9 ne sont pas vérifiables depuis ce dépôt isolé. Render doit seulement configurer les deux variables privées avec les mêmes valeurs et rejouer la recette HTTP ; cela reste hors de cette mission. Le profil Producteur `Service indisponible` est indépendant.


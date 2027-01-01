# JN-ADMIN-JN-AUTH-ISSUER-050 | Rapport

## Décision

**PASS sous réserve de la connexion réelle au fournisseur JN/M9.** L’émetteur signé est préparé et qualifié dans l’environnement isolé. Le dépôt Backend accessible ne contient pas le code du fournisseur login JN/M9 ; aucune émission M9 réelle, configuration Render ou recette de production n’a donc été déclarée.

## Réalisation

- module interne `app/jn_auth_issuer050.py` sans route publique ;
- conservation du login Directeur JN et de l’en-tête `Authorization` ;
- claims `iss`, `aud`, `role=director_jn`, `permissions=[tracking.read]`, `iat`, `exp`, `jti` et scope serveur ;
- clé privée partagée lue uniquement depuis `TRACKING_JN_BRIDGE_SECRET` ;
- refus des contextes non authentifiés, partenaires, rôles falsifiés, issuer/secret absents et assertions expirées ou falsifiées ;
- aucune migration, aucun compte, aucune modification M9/A07/production.

## Tests exécutés

PostgreSQL 16.2 jetable, HTTP local et données synthétiques :

- `test050.py` : 8 groupes PASS ;
- `test047.py` : 6 groupes PASS ;
- `test046.py` : PASS ;
- `test043.py` : 42 requêtes HTTP, 6 groupes PASS (`200:13, 201:17, 401:1, 403:4, 404:2, 409:1, 422:4`) ;
- compilation Python : PASS ;
- archive et manifeste SHA-256 : PASS ; aucune chaîne de connexion, clé ou mot de passe livré.

## Vérifié / non exécuté

**Vérifié :** contrat de génération et de validation, claims, expirations, signatures, permissions, isolation des organisations et conservation des événements pseudonymisés.

**Non exécuté :** authentification réelle M9, émission par le fournisseur JN actif, configuration Render et déploiement. Ces opérations restent hors périmètre de cette mission.


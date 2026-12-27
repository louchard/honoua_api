# Honoua — TRACKING-PHASE1-BE-COMPTES-008A
27 décembre 2026, Europe/Paris. GO sous réserve pour poursuivre en local. NO GO pour ouverture distante.

GitHub louchard/honoua_api. La référence 24a588e6ead675c0b4a566ac665a1c7dcb3268ef concerne render.yaml. La branche tracking-mvp-004-backend pointe sur 4b7ea592ef4e2f7bda1073d4afe64a3edbda3a36. Adaptation locale de tracking-phase1-comptes-008 au SHA 8f357d9f647967f65da60888428b1277ae8189e0 qui contient déjà les modèles et routes de comptes. Aucun push ni déploiement.

## Contrat et matrice
POST /tracking/phase1/sessions avec account_id et password donne 201 et token Bearer opaque valable 3600 s. GET /tracking/phase1/me renvoie id, display_name, role, permissions. DELETE /tracking/phase1/sessions/current révoque (204). Le serveur conserve le condensat du jeton et dérive le mot de passe avec scrypt salé. 401 si session absente, invalide, expirée ou révoquée. 403 si rôle ou périmètre interdit. X-Partner-Id refusé. Création réservée à provision() côté serveur. Un acteur métier par organisation de test, directeur rattaché à un magasin. Les identifiants de chemin sont contrôlés contre la session. destination_id remplace store_id dans la commande d’expédition. Clé de rejeu par acteur, conflit 409 si contenu différent. Les clés historiques ne sont pas reprises.

|Profil|Routes métier accessibles dans ce lot|Droits déclarés seulement|
|---|---|---|
|Producteur|famille, produit, QR, expédition, historique concerné|récolte, lot|
|Transformateur|réception, stock, historique|ingrédients, transformation, QR après reconditionnement|
|Grossiste|réception, stock, historique|expédition aval, palette client|
|Magasin|réception, stock, historique|—|
|Restaurateur|réception, stock, historique|—|
|Directeur JN|historique de son magasin en lecture seule|—|

POST /tracking/phase1/permissions/check avec action vérifie le rôle seul. Les routes contrôlent ensuite la propriété. Aucun droit de réécriture historique. Voir qualify.py pour les corps et chemins exacts.

## Qualification
PASS sur deux routeurs GitHub adaptés, montés avec FastAPI TestClient et sessions SQLAlchemy vers PostgreSQL 16.2 local neuf. Huit comptes temporaires, dont deux producteurs et deux magasins. Un parcours complet producteur vers magasin. Tests des autres profils limités aux sessions et contrôles codés dans le banc. Secrets éphémères non exportés. Aucune connexion manuelle disponible sur Render.
Rejeu Linux dans une copie isolée vide avec Python 3.12, pip install fastapi httpx sqlalchemy psycopg2-binary pgserver==0.1.4 puis python qualify.py sans option -O. Le serveur s’arrête en sortie. Le répertoire temporaire contient uniquement des données de test. Pour annuler, écarter la copie locale. Aucun changement de base active.

## Réserves
NON EXÉCUTÉ pour app.main complet, CORS Authorization, Frontend, Render, concurrence et reprise des anciens partenaires. Avant diffusion, prévoir limitation des connexions, qualification des flux aval, revue du rattachement des comptes existants, provisionnement durable et canal sécurisé. Ne pas substituer ces routes au service actif sans adapter le Frontend.

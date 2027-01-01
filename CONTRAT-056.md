# JN-TRACKING-M9-BE-COLLECTE-056

## Périmètre

Le correctif qualifie uniquement le banc Tracking isolé 053. Il ne modifie
aucun Frontend, M9, A07 ou service Render.

Les trois surfaces sont identifiées par :

- app_honoua pour app.honoua.com ;
- jn_m9 pour honoua-m9-frontend.onrender.com ;
- jn_m015 pour honoua-m015-frontend.onrender.com.

## Collecte

POST /tracking/admin/analytics/events accepte les événements publics sans
authentification et les événements authentifiés avec une session partenaire.
Le rôle et l’organisation authentifiés sont déduits côté serveur. Les
identifiants client sont HMACés avec TRACKING_ANALYTICS_PEPPER.

La colonne surface est ajoutée par migration056.sql à la table existante
tracking_analytics_043.events. Les anciennes lignes reçoivent unknown. Le
Backend refuse un Origin absent de TRACKING_ANALYTICS_ALLOWED_ORIGINS. Un
wildcard est invalide. Pour les trois domaines connus, l’Origin doit
correspondre à la surface déclarée.

Les pages et écrans sont des noms propres. Les URLs, paramètres, fragments,
User-Agent bruts, données sensibles et parcours d’administration sont refusés.
Le navigateur doit être une étiquette normalisée. Les erreurs, abandons,
rejeux et contenus contradictoires conservent les règles 043.

## Lecture

Le Directeur JN conserve les routes de lecture et d’export 043. Les filtres
ajoutés sont page et surface, en complément de source, device, actor_role,
journey et période. Les partenaires restent en 403. Les événements d’une
autre organisation restent invisibles.

## Recette

Le banc 056 utilise PostgreSQL 16.2, trois Origins explicites, un seul compte
partenaire fictif temporaire et un Directeur JN fictif. Il vérifie la collecte
des trois surfaces, l’idempotence, les payloads invalides, les agrégations, les
sessions, les erreurs, les abandons, les exports, les refus d’accès et le
rollback.

La preuve d’une nouvelle session dans un navigateur vierge sur les trois
Frontends relève de la recette Render et n’est pas déclarée exécutée par ce
correctif Backend.

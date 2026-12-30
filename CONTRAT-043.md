# Honoua JN Administration | Contrat Backend 043

Version 043.1, environnement Tracking isolé uniquement. Le Frontend n’est pas modifié dans cette mission.

## Routes

Le préfixe est `/tracking/admin/analytics`.

| Route | Accès | Rôle |
|---|---|---|
| `POST /events` | public contrôlé | enregistre un événement client avec un identifiant de session opaque |
| `GET /summary` | session existante | agrégations journalières, hebdomadaires ou mensuelles |
| `GET /sessions` | session existante | liste pseudonymisée des sessions |
| `GET /sessions/{session_id}` | session existante | détail écran par écran |
| `GET /errors-abandons` | session existante | erreurs et abandons agrégés |
| `GET /export?format=csv\|xlsx` | session existante | export filtré |

Les cinq routes de lecture et d’export exigent une session dont le rôle serveur est `director_jn`. Aucun rôle, compte, organisation, site ou identifiant n’est accepté depuis le navigateur. Les comptes partenaires reçoivent 403. Une session absente, expirée ou révoquée reçoit 401.

## Événement d’entrée

Le corps impose `client_session`, `client_event_id`, `event_type`, `browser` et accepte `client_visitor`, `page`, `from_screen`, `to_screen`, `source`, `device`, `journey` et `data`. Les types sont `session_start`, `page_view`, `navigation`, `product_search`, `product_view`, `qr_scan`, `cart_add`, `guidance_start`, `error`, `abandonment` et `session_end`.

`client_session`, `client_visitor` et `client_event_id` servent uniquement à dériver des HMAC avec le secret privé `TRACKING_ANALYTICS_PEPPER`. Le Backend ne stocke jamais leur valeur d’origine. L’identifiant renvoyé est une chaîne hexadécimale de 64 caractères. Un rejeu identique renvoie 200 et `duplicate`. Le même identifiant avec un contenu différent renvoie 409.

`source` accepte par exemple `linkedin`, `qr_store` et `direct`. `device` accepte `desktop`, `tablet`, `mobile` et `unknown`. Le rôle est déduit de la session serveur si une session est présentée, sinon `anonymous`. Le corps ne peut pas le désigner.

Les données libres sont limitées à des indicateurs de parcours. `product_ref`, `query_ref` et `qr_ref` sont HMACés avant stockage. Les clés d’adresse IP, email, téléphone, mot de passe, jeton, autorisation, identifiant de compte et utilisateur sont refusées. Les pages et écrans ne peuvent contenir ni URL, ni query string, ni fragment. Aucune adresse IP brute n’est lue ou enregistrée.

## Lecture et filtres

`GET /summary` accepte `period=day|week|month`, `date_from`, `date_to`, `source`, `device`, `actor_role` et `journey`. Le paramètre `actor_role` est intentionnellement distinct de `role` afin de ne pas être confondu avec une tentative de surclassement d’identité. La réponse contient `state=data|empty`, `total`, `data` et `message`. La série retourne visites, visiteurs uniques, sessions et origines. `loading` relève de l’état d’affichage du Frontend pendant la requête.

`GET /sessions` retourne les identifiants pseudonymisés, les bornes temporelles, le nombre d’événements, la source, le parcours et l’état de fin. `GET /sessions/{session_id}` retourne les écrans, transitions, événements, appareil, navigateur, rôle serveur, parcours et indicateurs autorisés. Une session qui ne relève pas de l’organisation du Directeur reçoit 404.

`GET /errors-abandons` regroupe les types `error` et `abandonment` par parcours. Les exports contiennent uniquement les colonnes pseudonymisées du contrat. Le CSV est UTF-8 avec BOM pour les tableurs. Le XLSX est un classeur minimal compatible Excel. L’en-tête `X-Honoua-Analytics-State` vaut `data` ou `empty`.

## Conservation et suppression

Les événements sont séparés du modèle métier dans le schéma PostgreSQL `tracking_analytics_043`. La migration crée la fonction SQL `tracking_analytics_043.purge_before(cutoff)`, qui supprime les événements antérieurs à une date passée. La durée de conservation doit être configurée par le QG avant exploitation. Aucun ordonnanceur ni purge automatique n’est installé dans ce correctif.

Le retour arrière exécute `rollback043.sql`. Le schéma devient `tracking_analytics_043_archive` et les événements restent conservés hors des routes 043. Une réinstallation de `migration043.sql` réactive l’archive sans perte. Les droits SQL à accorder au service doivent rester limités à ce schéma et à la fonction de purge. La qualification de ces droits sur Render reste à effectuer.

## Limites

Ce correctif ne modifie pas le Frontend, ne certifie pas l’adresse IP d’un visiteur, ne met en place aucun cookie, ne géocode pas, ne calcule aucun indicateur carbone et ne fournit aucun compte administrateur. Les tests utilisent uniquement des comptes et événements synthétiques sur PostgreSQL local.

# Honoua JN Administration | Émetteur d’assertion isolé 050

Version 050.1, dérivée du Backend assertion 047 (`ea3201bf0d585d8392f794fdf65136a69ba2760e`). Cette livraison prépare l’émetteur côté service JN isolé sans remplacer ni modifier le login Directeur JN existant.

## Portée et isolation

`app/jn_auth_issuer050.py` est un module interne, sans route HTTP et sans endpoint d’inscription ou d’émission public. Il ne peut être appelé qu’après validation de la session existante du Directeur JN, matérialisée par `JNDirectorContext`. Les champs du navigateur ne doivent jamais construire ce contexte.

Le dépôt Backend accessible ne contient pas le fournisseur M9/login JN lui-même. L’émetteur 050 est donc un adaptateur de contrat et un banc isolé ; il ne prétend pas modifier M9 ni prouver une connexion M9 réelle.

## Variables privées isolées

- `TRACKING_JN_BRIDGE_SECRET` : clé HMAC privée, au moins 32 caractères, identique entre l’émetteur JN isolé et le Backend Tracking isolé ; jamais dans le code, GitHub, les logs ou le navigateur.
- `TRACKING_JN_BRIDGE_ISSUER` : identifiant exact de l’émetteur, généralement une URI, configuré uniquement dans les services isolés.

Une clé absente, trop courte ou un issuer absent/invalide bloque l’émission. La rotation de la clé révoque les assertions précédentes.

## Assertion émise

Format : `base64url(header).base64url(payload).base64url(signature)` avec HMAC-SHA256.

Header :

```json
{"alg":"HS256","typ":"HonouaJN"}
```

Claims produits par `issue_assertion` :

```json
{
  "iss": "<TRACKING_JN_BRIDGE_ISSUER>",
  "sub": "identifiant-opaque-du-directeur",
  "scope": "organisation-ou-site-validé-par-le-login",
  "role": "director_jn",
  "permissions": ["tracking.read"],
  "aud": "honoua-tracking-admin",
  "iat": 1767100000,
  "exp": 1767100300,
  "jti": "identifiant-aléatoire-unique"
}
```

La durée par défaut est de 300 secondes et ne peut pas dépasser 3 600 secondes. `sub` et `scope` proviennent uniquement de la session JN serveur ; le rôle et la permission sont fixés par le module, pas par le navigateur.

## Transmission

Le service JN remet le jeton au Frontend ou au Backend appelant dans l’en-tête existant `Authorization: Bearer <assertion>`. Le Frontend ne lit ni ne stocke la clé. Le Backend 047 vérifie l’issuer, l’audience, le rôle, la permission, le scope, les dates et la signature avant les statistiques, sessions, détails ou exports.

## Contrôles et limites

Le banc 050 vérifie les assertions valides, expirées, falsifiées, sans permission, d’un autre rôle, d’un autre issuer et les configurations privées manquantes. Il ne contacte ni M9, ni Render, ni la production et ne crée aucun compte. L’activation réelle reste soumise à une recette séparée de Render avec le fournisseur JN/M9 effectivement configuré.


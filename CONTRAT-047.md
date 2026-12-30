# Honoua JN Administration | Contrat d’assertion JN 047

Version 047.1, dérivée du pont Backend 046 (`df9fdc72a8ab0c9e3784c9017f8b0bb987bcd4de`). Le login Directeur JN reste celui qui existe déjà ; aucun compte administrateur n’est créé par Tracking.

## Flux d’autorisation

Le login JN authentifie le Directeur et remet au Backend Tracking une assertion courte signée. Le Frontend conserve l’en-tête `Authorization: Bearer <jeton>` ; il ne connaît jamais la clé de signature. Le Backend ne fait confiance ni au rôle ni à l’organisation envoyés par un navigateur : il vérifie la signature et tous les claims avant d’utiliser `scope` pour isoler les statistiques.

Une session Tracking `director_jn` valide reste acceptée pour la compatibilité 046. Une session partenaire valide reçoit `403` et n’est jamais convertie en assertion JN.

## Contrat de l’assertion

Format compact à trois segments : `base64url(header).base64url(payload).base64url(signature)`. La signature est `HMAC-SHA256(header + "." + payload)` avec la clé privée partagée `TRACKING_JN_BRIDGE_SECRET`.

Header obligatoire :

```json
{"alg":"HS256","typ":"HonouaJN"}
```

Claims obligatoires :

| Claim | Règle |
|---|---|
| `iss` | valeur exacte de `TRACKING_JN_BRIDGE_ISSUER`, configurée dans l’environnement isolé ; absente ou différente = `401` |
| `sub` | identifiant opaque du Directeur, jamais une adresse e-mail ; identifiant sûr de 1 à 36 caractères |
| `scope` | organisation/site autorisé, identifiant sûr de 1 à 36 caractères |
| `role` | exactement `director_jn` |
| `permissions` | tableau contenant `tracking.read` |
| `aud` | exactement `honoua-tracking-admin` |
| `iat` | entier, au plus 30 secondes dans le futur |
| `exp` | entier strictement futur ; durée `exp - iat` ≤ 3 600 secondes |
| `jti` | identifiant opaque sûr, unique par émission |

Le fournisseur JN et Tracking reçoivent la même valeur privée dans leurs variables d’environnement ; elle n’est ni committée, ni journalisée, ni exposée au navigateur. La rotation de cette clé révoque immédiatement les assertions antérieures. L’expiration est contrôlée à chaque requête ; aucune purge automatique d’événements n’est activée.

## Réponses d’erreur

- `401` : en-tête absent, jeton mal formé, signature falsifiée, émetteur/audience/claims temporels invalides ou assertion expirée.
- `403` : rôle différent de `director_jn` ou permission `tracking.read` absente, ainsi que tout compte partenaire.
- `503` : clé ou émetteur non configuré côté Backend.

## Routes protégées

Sous `/tracking/admin/analytics` :

| Route | Autorisation |
|---|---|
| `GET /auth-bridge/me` | Directeur JN existant, assertion ou session Tracking |
| `GET /summary` | Directeur JN uniquement |
| `GET /sessions` | Directeur JN uniquement |
| `GET /sessions/{session_id}` | Directeur JN et organisation du scope |
| `GET /errors-abandons` | Directeur JN uniquement |
| `GET /export?format=csv\|xlsx` | Directeur JN uniquement |

Les événements collectés par `POST /events` restent pseudonymisés et séparés du contrôle d’administration. Aucune migration ni modification de données n’est nécessaire.

## Intégration fournisseur

Le fournisseur de login JN doit produire exactement ces claims et signer côté serveur avec la clé partagée. Le dépôt Backend accessible ne contient pas le fournisseur JN/M9 ; sa production effective ne peut donc pas être déclarée exécutée dans ce banc. Render devra vérifier l’émission réelle avant toute activation, sans changer M9, A07 ou la production dans cette mission.


# Honoua JN Administration | Contrat Auth Bridge 046

Version 046.1. Le pont fonctionne sur le Backend Tracking isolé et ne crée aucun compte Directeur JN.

## Principe

Le Directeur se connecte avec son login JN existant. Le service JN qui a authentifié cette session remet au Backend Tracking une assertion courte signée avec `TRACKING_JN_BRIDGE_SECRET`. Le Frontend ne connaît jamais ce secret. Il transmet uniquement l’en-tête `Authorization: Bearer <assertion>` aux routes Tracking.

Le Backend conserve aussi la compatibilité avec une session Tracking `director_jn` déjà existante. Les deux sources retournent la même autorisation de lecture. La priorité est donnée à la session Tracking valide, puis à l’assertion JN.

## Assertion signée

L’assertion est un jeton compact en trois segments `base64url(header).base64url(payload).base64url(signature)` avec HMAC-SHA256. Le header impose `alg=HS256` et `typ=HonouaJN`. Le payload minimum est :

```json
{
  "sub": "identifiant-pseudonyme-du-directeur",
  "scope": "identifiant-organisation-ou-site",
  "role": "director_jn",
  "permissions": ["tracking.read"],
  "aud": "honoua-tracking-admin",
  "iat": 1767100000,
  "exp": 1767100300,
  "jti": "identifiant-unique-court"
}
```

`sub`, `scope` et `jti` ne sont pas publiés. `scope` sert uniquement à isoler les statistiques du Directeur. La durée maximale acceptée est d’une heure. `exp`, `iat`, l’audience, le rôle, la permission et la signature sont contrôlés côté serveur. Un jeton expiré ou falsifié reçoit 401. Une assertion portant un autre rôle ou sans permission reçoit 403. Une clé absente ou trop courte produit 503.

## Routes

Les routes existantes restent sous `/tracking/admin/analytics`.

| Route | Autorisation |
|---|---|
| `GET /auth-bridge/me` | Directeur JN existant, assertion ou session Tracking |
| `GET /summary` | Directeur JN uniquement |
| `GET /sessions` | Directeur JN uniquement |
| `GET /sessions/{session_id}` | Directeur JN uniquement et scope correspondant |
| `GET /errors-abandons` | Directeur JN uniquement |
| `GET /export?format=csv\|xlsx` | Directeur JN uniquement |
| `POST /events` | collecte pseudonymisée, sans permission d’administration |

Les partenaires reçoivent 403. Une session absente reçoit 401. Les filtres, exports et détails restent ceux du contrat 043. Les événements et leurs pseudonymes ne sont ni modifiés ni déchiffrés par le pont.

## Dépendance d’intégration

Le fournisseur de login JN doit signer l’assertion avec le secret privé partagé configuré côté Backend isolé. Le secret ne doit être ni commité, ni journalisé, ni exposé au navigateur. La recette Render doit vérifier la configuration du secret et la production de l’assertion par le login JN avant toute mise en ligne. Aucun endpoint public d’inscription ou de création d’administrateur n’est ajouté.

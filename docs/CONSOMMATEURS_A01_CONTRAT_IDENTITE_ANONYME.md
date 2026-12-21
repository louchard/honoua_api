# CONSOMMATEURS-A01 — Contrat d'identité anonyme

Statut : contrat Backend A01.4, non déployé.

## Principes

- L'utilisation générale de l'application reste possible sans compte.
- Le Backend émet un jeton opaque aléatoire et ne conserve que son empreinte SHA-256.
- Le jeton est transmis uniquement dans l'en-tête `Authorization: Bearer <jeton>`.
- Le Backend déduit l'identité anonyme du jeton. Il ignore et refuse tout `X-Honoua-User-Id` sur les routes protégées.
- Un jeton valide donne accès uniquement à l'historique de l'identité anonyme correspondante.
- Le jeton n'établit pas l'identité civile de la personne qui le présente.
- Le jeton, son empreinte et l'en-tête `Authorization` ne doivent jamais être écrits dans les journaux applicatifs.
- Les anciens historiques ne sont jamais rattachés automatiquement à partir de leur ancien `user_id`.

## Cycle de vie

### Émission

`POST /api/anonymous-sessions`

Réponse `201` :

```json
{
  "token": "secret retourné une seule fois",
  "token_type": "Bearer",
  "expires_at": "2027-12-13T12:00:00Z"
}
```

Le navigateur conserve le jeton dans son stockage local. Si ce stockage est effacé avant qu'un futur mécanisme de récupération soit défini, l'accès à l'historique associé est perdu.

### Révocation

`DELETE /api/anonymous-sessions/current`

- En-tête requis : `Authorization: Bearer <jeton>`.
- Réponse `204` après révocation.
- Un jeton révoqué reçoit ensuite `401 TOKEN_REVOKED`.

### Expiration

La durée est configurable côté serveur. La valeur initiale proposée est de 365 jours. Une rotation pourra être ajoutée sans exposer l'ancien jeton.

## Historique des paniers

### Enregistrement

`POST /api/cart/history`

En-têtes :

- `Authorization: Bearer <jeton>` obligatoire ;
- `Idempotency-Key: <valeur opaque>` obligatoire ;
- `X-Honoua-User-Id` interdit.

La clé d'idempotence est unique dans le périmètre de l'identité anonyme. La répétition du même corps avec la même clé retourne le même enregistrement. La répétition de la clé avec un corps différent retourne `409 IDEMPOTENCY_CONFLICT`.

### Lecture

`GET /api/cart/history?limit=50`

- `Authorization: Bearer <jeton>` obligatoire ;
- aucun identifiant utilisateur n'est accepté dans l'URL, le corps ou un en-tête métier.

## Erreurs

| HTTP | Code | Sens |
| ---: | --- | --- |
| 400 | `USER_ID_FORBIDDEN` | Tentative de désigner directement un utilisateur |
| 401 | `TOKEN_MISSING` | Jeton absent |
| 401 | `TOKEN_INVALID` | Jeton inconnu ou mal formé |
| 401 | `TOKEN_EXPIRED` | Jeton expiré |
| 401 | `TOKEN_REVOKED` | Jeton révoqué |
| 409 | `IDEMPOTENCY_CONFLICT` | Clé déjà utilisée avec un autre panier |
| 422 | `IDEMPOTENCY_KEY_INVALID` | Clé absente ou invalide |
| 500 | `CART_HISTORY_WRITE_FAILED` | Écriture non confirmée ; le client peut répéter la même clé |

## Données historiques

- `honou.co2_cart_history` devient la source de référence des paniers CO2.
- `public.emission_calculations` reste une source technique distincte et ne doit pas être fusionnée silencieusement.
- Les lignes historiques existantes restent conservées avec leur ancien `user_id` et sans `anonymous_subject_id`.
- Elles ne sont pas exposées par les routes protégées tant qu'un mécanisme de revendication légitime n'a pas été validé.

## Sécurité opérationnelle

- Génération par un générateur cryptographique, avec au moins 256 bits d'entropie.
- Comparaison sur l'empreinte SHA-256 indexée ; aucun jeton brut en base.
- CORS limité aux origines autorisées et en-tête `Authorization` explicitement admis.
- Masquage obligatoire des en-têtes sensibles dans les journaux et outils de diagnostic.
- Aucune transmission du jeton dans une URL, un paramètre de requête ou un message d'erreur.

## Raccordement Frontend requis avant bascule

1. Dans app/static/js/honoua-core.js, faire attendre la promesse de saveCartHistoryFromCart par le gestionnaire de validation. Contrôler les sorties anticipées (panier vide ou total non positif). Distinguer « non envoyé », « en attente » et « enregistré ». Garder les calculs existants.
2. Initialiser une seule session par navigateur, synchroniser les onglets et réutiliser le secret. Limiter les requêtes à une origine HTTPS approuvée, sans redirection ni surcharge libre de CART_HISTORY_ENDPOINT. Protéger le stockage contre les scripts tiers et les injections. Purger le secret après révocation confirmée. Tout porteur du secret peut lire les paniers. Effacement, expiration ou révocation font perdre cet accès. Ne pas imposer de compte.
3. Supprimer X-Honoua-User-Id partout. Avant le premier envoi, enregistrer durablement le corps figé et une clé UUID aléatoire par validation logique dans la file de la session. Réutiliser cette entrée pour double clic, interruption ou reprise. Deux validations distinctes ont deux clés même si leurs totaux coïncident. Clé de 16 à 128 caractères ASCII visibles sans espace. Envoyer Content-Type application/json et les deux en-têtes requis sur le POST panier.
4. Ne confirmer que sur HTTP 200 avec status égal à ok et id présent. Conserver le reçu puis retirer l'entrée en attente. Sur délai dépassé, coupure ou 5xx, réessayer avec temporisation bornée, même jeton, même clé et même corps. Sur 401 suspendre la file, sans transfert à une nouvelle identité. Sur 409 arrêter et vérifier le reçu initial. Sur 400 ou 422 corriger le client. Ne jamais régénérer une clé pour contourner un conflit.
5. Dans app/static/js/suivi-co2.js, raccorder le GET authentifié avant de lever __SUIVI_CO2_HISTORY_DISABLED. Ne pas confondre tableau vide et lecture en échec. Valider le parcours dans un navigateur avant ouverture.

### Exemple de corps et de reçu

```json
{"total_co2_g":1234,"nb_articles":3,"nb_distinct_products":2,"total_distance_km":14.5,"days_captured_by_tree":1.2,"tree_equivalent":0.4}
```

Six champs obligatoires non négatifs. Les trois premiers sont des entiers en grammes de CO₂, articles et produits distincts. Afficher 1,234 kg pour 1234 g. Les trois derniers représentent km, jours et équivalent arbre. La table créée utilise NUMERIC(10,2), avec arrondi possible au-delà de deux décimales. Ne pas arrondir différemment entre tentatives.

```json
{"id":42,"status":"ok","validated_at":"2026-12-13T12:00:00Z","period_month":"2026-12","period_week":"2026-W50","idempotent_replay":false}
```

La répétition retourne le même id avec idempotent_replay à true. Le GET renvoie un tableau des six mesures enrichies de id, created_at, period_type et period_label. Limite par défaut 50, bornée entre 1 et 200. Aucun autre paramètre. Les erreurs métier utilisent detail.code et detail.message, dont TOKEN_ISSUE_FAILED et CART_HISTORY_READ_FAILED (500). Une validation FastAPI peut retourner une liste detail (422, notamment champ supplémentaire). Prévoir aussi une réponse réseau ou serveur sans JSON exploitable. Ne jamais journaliser les corps bruts.

# Honoua Tracking • Comptes professionnels 030

## Inscription et session
Le préfixe des nouvelles routes est /tracking/phase4. Les échanges se font en JSON sur HTTPS. Conserver le jeton en mémoire. Ne pas journaliser les corps, invitations, jetons ou en-têtes. Aucune dépendance au JN pour les cinq rôles partenaires.

Depuis 035, l’opérateur habilité émet un lot privé de cinq invitations fictives avec `python invite033.py issue-all`. Chaque fichier privé contient l’adresse, l’identifiant d’établissement et le jeton à transmettre au seul destinataire. Une invitation vaut 24 h et ne peut créer qu’un compte. Le rôle provient du registre PostgreSQL. Tout échec de création annule la consommation. Les codes 030 autonomes et les anciens jetons 033 sans identité liée sont refusés. Aucun envoi automatique de courriel. Voir ADMIN-035.md.

POST /accounts crée en transaction l’organisation, le partenaire, le compte, l’empreinte scrypt et le profil. Le magasin reçoit son site côté serveur. Les six champs communs sont email, business_id, display_name, legal_name, activity et locality. Ajouter specifics, invitation et password. Exemple synthétique de structure, les deux derniers champs sensibles sont à renseigner dans le formulaire privé.

```json
{
  "email":"demo@example.org",
  "business_id":"DEMO-000001",
  "display_name":"Verger de démonstration",
  "legal_name":"Exploitation fictive",
  "activity":"Arboriculture",
  "locality":"Commune fictive",
  "specifics":{"production_type":"Pommes"}
}
```

| Rôle de l’invitation | Seule clé de specifics | Droits 030 |
|---|---|---|
| producer | production_type | Profil, publication et catalogue propre |
| wholesaler | distribution_area | Profil et publication |
| transformer | process_type | Profil et publication |
| restaurateur | cuisine_type | Profil et publication |
| store | store_format | Profil et publication |
| director_jn | aucune | Pas de création ni écriture partenaire. Login JN conservé |

Les champs textuels sont obligatoires, 200 caractères maximum, localité 150. L’identifiant d’établissement est unique après normalisation en majuscules et retrait des espaces, points et tirets, 6 à 64 caractères alphanumériques ASCII. Aucune vérification SIRET officielle. Email unique sans distinction de casse. Mot de passe de 12 à 128 caractères, au moins 5 caractères distincts. Un établissement correspond à un compte initial. Aucun rattachement automatique à un tiers ou aux comptes 008Q.

201 renvoie id, display_name et role. POST /sessions avec email et password renvoie 201 avec token, expires_in et role. La connexion existante POST /tracking/phase1/sessions par account_id reste utilisable. GET /tracking/phase1/me et DELETE /tracking/phase1/sessions/current utilisent le même Bearer. Le tableau permissions de /me reste celui de 020. La table ci-dessus décrit les nouvelles routes. L’autorisation effective est contrôlée par le serveur.

## Données privées et publiques
- GET /profile sous Bearer retourne son propre profil déclaré et la publication en cours. Les anciens comptes sans profil 030 renvoient 404. PUT /profile remplace display_name, legal_name, activity, locality et specifics, sans changement de rôle, d’adresse ni de rattachement. Cette modification retire la publication.
- PUT /publication avec visible booléen, show_activity facultatif et product_ids facultatif (100 maximum, réservés au Producteur). La publication est un instantané. Refaire la publication après modification du catalogue. visible=false retire la fiche.
- GET /public/{account_id} sans jeton renvoie 404 par défaut. Après publication, seules les valeurs display_name, role, source=declared, products (noms) et éventuellement activity sont publiées. Aucun SKU, identifiant professionnel, email, preuve, stock ou journal. Le nom commercial du magasin reste visible aux producteurs authentifiés via les destinations 020. Ne pas y inscrire de coordonnées privées.
- Les données sont déclaratives. Aucun calcul carbone, aucune certification d’origine ni transmission automatique au JN.

## Catalogue Producteur
- POST /categories avec name (120 maximum), puis PUT /categories/{id} pour renommer la catégorie et ses familles de même libellé chez ce Producteur.
- POST /tracking/partners/{id issu de me}/families avec name, category (libellé), season facultatif et idempotency_key. POST /tracking/families/{id}/products avec name, sku facultatif et idempotency_key. Conserver une clé distincte de 8 à 180 caractères par opération et la réutiliser à contenu identique après interruption. Les deux créations 020 restent compatibles avec les catégories textuelles libres. Choisir le libellé exact de la catégorie dans le sélecteur. Les anciens libellés ne sont pas importés automatiquement.
- PUT /families/{id} avec name, category et season, PUT /products/{id} avec name et sku. Les champs facultatifs omis sont vidés. Les associations au Producteur et à la famille ne sont pas modifiables.
- GET /catalog?q=texte retourne categories, families et products du seul Producteur. Filtre indépendant sur le nom de chaque collection. Catalogue entier chargé par producteur sur ce MVP.
- 401 pour connexion refusée ou session non valide. 403 pour invitation invalide, accès interdit ou falsification. 404 pour profil absent ou non publié. 409 pour conflit ou doublon. 422 pour saisie invalide. 503 pour clé indisponible. Aucune relance automatique d’inscription après un 409. Tenter la connexion en cas de réponse perdue.

## Installation et retour arrière
La procédure officielle figure dans ADMIN-035.md. La commande utilise TRACKING_DATABASE_URL et TRACKING_INVITATION_PEPPER. L’API utilise sa connexion DATABASE_URL habituelle au même PostgreSQL Tracking et le même TRACKING_INVITATION_PEPPER. Un secret absent ou une base indisponible bloque les inscriptions (503). La connexion des comptes existants est indépendante de ces invitations.

Le banc de référence se lance par `python test035.py` depuis la racine du dépôt sous Linux, Python 3.12 sans optimisation et utilisateur non root, après installation de requirements-030-test.txt. Il exécute aussi les régressions 030 et 020 sur un PostgreSQL jetable. Ne pas lancer le banc sur Render.

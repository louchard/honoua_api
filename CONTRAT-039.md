# Honoua Tracking | Inscription partenaire 039.1

**Portée** — API JSON du banc Tracking isolé. Le préfixe v5 est `/tracking/phase5`. Les routes 030 et les sessions 008B/011 restent actives. L’export `python openapi039.py` produit le contrat OpenAPI des huit opérations 039. La maquette 038 sert de référence fonctionnelle. Le Frontend n’est pas livré ici.

## 1. Entrer dans le parcours

L’opérateur habilité remet séparément les trois éléments de l’invitation 035. Le client les désigne ici par **preuve**. Cela signifie trois champs JSON à la racine, `email` professionnel, `business_id` d’établissement et `invitation` privée. L’invitation vaut 24 h à compter de l’émission, pour une seule identité et un seul rôle. Elle ne donne aucun droit de session partenaire. Ne placer ces éléments ni dans une URL, ni dans la télémétrie, ni dans un stockage navigateur persistant. Utiliser HTTPS hors boucle locale. Exclure les corps et l’en-tête Authorization des journaux.

Le Directeur JN poursuit son parcours de connexion JN existant. Il n’existe ni option d’inscription Directeur, ni rattachement automatique au compte d’un magasin.

| Invitation 035 | Rôle renvoyé | Sens de `activity.service_type` dans le profil 030 | Catalogue d’inscription |
|---|---|---|---|
| Producteur | producer | production_type | 1 à 100 lignes |
| Grossiste | wholesaler | distribution_area | vide |
| Transformateur | transformer | process_type | vide |
| Restaurateur | restaurateur | cuisine_type | vide |
| Magasin | store | store_format | vide |

L’écran affiche le rôle renvoyé par le serveur. En cas d’erreur d’attribution, demander une autre invitation à l’opérateur. `activity.position` désigne la fonction humaine du responsable. Elle n’ouvre aucun droit. Les clés `role`, `actor_id`, `organization_id`, `store_id`, `account_id` et les identifiants de produits ne sont jamais des entrées du formulaire. Aucune route v5 n’admet de paramètres de requête.

## 2. Brouillon et validation

| Méthode et suffixe v5 | Corps | Succès |
|---|---|---|
| POST /draft/open | preuve | 200 avec role, revision et blocks. Sans brouillon, revision vaut null et blocks vaut {} |
| PUT /draft | preuve, revision, blocks | 200 avec le nouvel état. Remplace les blocs, conserver ceux déjà saisis |
| POST /draft/abandon | preuve, revision | 204. Supprime uniquement le brouillon. L’invitation reste utilisable jusqu’à son terme |
| POST /accounts | preuve, revision, password, reviewed, profile | 201 avec id, role et display_name. Se connecter ensuite |

Envoyer `revision: null` pour la première écriture. Ensuite renvoyer l’UUID reçu, sans le fabriquer. Une sauvegarde de contenu identique restitue la même version. Une version différente avec modification provoque 409. Après interruption, rouvrir avec la preuve privée et présenter les données avant toute correction. Un brouillon est un sous-ensemble de blocs complets du profil. Aucune clé de connexion n’est conservée dans ces blocs. Avant la création du compte, la reprise utilise la preuve liée, sans session partenaire anticipée.

À la validation, envoyer le profil entier relu et corrigé et `reviewed: true`. Mot de passe de 12 à 128 caractères avec au moins cinq caractères distincts, transmis uniquement dans le corps de validation puis de connexion. L’organisation, le compte, l’empreinte scrypt, le profil, le catalogue et la publication éventuelle sont enregistrés dans la transaction qui consomme l’invitation et retire le brouillon. Une erreur annule tout. Un second succès pour une même invitation est interdit. Après perte de la réponse, tenter la connexion avant de recommencer.

## 3. Exemple synthétique de profile

```json
{
  "identity": {
    "legal_name": "Exploitation de démonstration",
    "display_name": "Verger des Essais",
    "first_name": "Prénom fictif",
    "last_name": "Nom fictif"
  },
  "address": {
    "street": "11 rue Fictive", "complement": "Quai B",
    "postal_code": "01234", "locality": "Commune fictive", "country": "FR"
  },
  "activity": {
    "position": "Responsable", "activity": "Arboriculture",
    "service_type": "Production de fruits"
  },
  "catalog": [
    {
      "category": "Fruits", "family": "Pommes", "product": "Pommes Gala",
      "variety": "Gala", "months": [9, 10, 11],
      "show_product": true, "show_variety": true, "show_months": true
    }
  ],
  "logistics": {
    "containers": [{"kind": "crate", "reusable": true}],
    "transport": [{"mode": "own_vehicle", "vehicle": "Fourgon", "energy": "Électricité"}]
  },
  "visibility": {"visible": true, "public_area": "Zone de démonstration"}
}
```

- **Identité** — Les quatre champs de l’exemple sont requis, le téléphone `phone` est facultatif. Utiliser le nom de structure comme nom d’affichage si le partenaire le choisit. Le nom commercial du magasin est aussi visible dans les destinations 020 des producteurs habilités. Aucun contact privé dans ce nom.
- **Adresse** — Numéro et voie regroupés, complément facultatif, code postal texte de 1 à 16 caractères, commune jusqu’à 150 et pays sur deux lettres majuscules. Pour FR, cinq chiffres sont exigés. La validation est syntaxique. Elle ne certifie ni l’existence de la voie ni la correspondance avec une position.
- **Activité** — Fonction et activité requises. Le type ou service facultatif est enregistré selon le rôle réel. Les libellés usuels sont limités à 200 caractères. Email unique sans casse et établissement unique après normalisation 035 en majuscules avec retrait des espaces, tirets et points, de 6 à 64 caractères alphanumériques ASCII.
- **Catalogue** — Catégorie de 120 caractères maximum, famille et produit obligatoires par ligne. Variété et liste de mois distincts de 1 à 12 facultatives. Disponibilité déclarée, sans quantité ni preuve de stock. Une famille relève d’une seule catégorie dans l’organisation. Le rapprochement applique NFKC, casse et espaces normalisés. Réutiliser la ligne existante ou choisir un libellé de produit distinct pour une variante. Un conflit de catégorie existante doit être réglé dans l’éditeur 030. Le retrait d’une ligne de la sélection conserve la référence 030. Les autres rôles omettent catalog ou envoient [].
- **Logistique** — De 1 à 30 contenants et de 1 à 20 transports. Types `pallet`, `crate`, `individual`, `other` avec `label` requis pour other. `reusable` facultatif. Modes `own_vehicle`, `carrier` ou `partner`. Véhicule et énergie facultatifs. Aucun traitement carbone.
- **Visibilité** — Privé par défaut. Uniquement sur activation explicite, le nom affiché, le rôle et l’activité sont publiés. Le partenaire peut ajouter une zone publique distincte `public_area` et un courriel public distinct `public_contact`. Chaque produit exige `show_product`, puis des choix séparés pour variété et mois. Le libellé produit est publié tel quel, y compris si le nom contient la variété. Prévisualiser les textes libres et empêcher toute saisie confidentielle dans ces textes. Aucun recopiage de la fiche privée. Remettre visible à false et omettre la zone et le contact pour dépublier.

## 4. Compte, coordonnées et consultation

Ouvrir une session par `POST /tracking/phase4/sessions` avec email et password. Conserver en mémoire le token de la réponse 201 et utiliser `Authorization: Bearer …`. Durée de session de 3 600 secondes. Consulter le rôle et les permissions via `GET /tracking/phase1/me`. Fermer via `DELETE /tracking/phase1/sessions/current`.

| Méthode et suffixe v5 | Accès | Comportement |
|---|---|---|
| GET /profile | Session du propriétaire | 200 avec complete, revision, id, role, source, email, business_id, profile et coordinates |
| PUT /profile | Même session | Envoyer revision et profile complet. Mise à jour, sélection et publication atomiques. Renvoie le profil 200 |
| PUT /profile/coordinates | Même session | Envoyer revision, latitude, longitude et confirmed à true. Renvoie le profil 200 avec nouvelle version |
| GET /public/{account_id} | Lecture publique | 200 avec projection filtrée ou 404 si masquée ou absente |

Si `complete` vaut false, proposer la complétion de `legacy` sans recréer de compte. Pour un profil 030 initial, revision vaut null. Lorsqu’une modification 030 rend une sélection incomplète, `incomplete_profile` permet de la corriger. Précharger le catalogue du producteur par `GET /tracking/phase4/catalog` et conserver les références existantes. Relire le profil après toute modification dans l’éditeur historique.

Coordonnées en degrés décimaux WGS84, latitude de −90 à 90 et longitude de −180 à 180. Les saisir après relecture de l’adresse enregistrée, sous sa révision courante. Sans confirmation, conserver null. La source `partner_confirmed` identifie une déclaration. Aucun géocodage externe ni calcul de distance. Une correction de l’adresse invalide la position.

La projection v5 renvoie display_name, role, activity si disponible, source `declared`, items et éventuellement public_area et public_contact. Les items contiennent uniquement product et, sur choix séparé, variety et months. L’ancienne URL phase4 conserve sa liste de noms products. Les deux vues partagent la même publication. L’ancien éditeur peut la remplacer ou la retirer. Adresse opérationnelle, coordonnées, responsable, identifiants, téléphone, emballages, transport et données internes ne font partie d’aucune projection publique.

## 5. Erreurs et reprise

Le corps d’erreur est un objet JSON à champ `detail` textuel. Piloter le comportement par statut HTTP.

| Statut | Conduite du Frontend |
|---|---|
| 401 | Reconnecter la session absente, expirée ou révoquée |
| 403 | Interrompre en cas d’invitation refusée, de rôle interdit ou de contexte imposé |
| 404 | Masquer une page absente ou privée. Aucun profil professionnel disponible pour un compte hors 030 |
| 409 | Relire la version. Vérifier l’unicité, le catalogue ou la consommation de l’invitation. Ne jamais écraser silencieusement |
| 422 | Corriger les blocs obligatoires, formats et clés interdites. Aucun écho des entrées sensibles |
| 503 | Conserver la saisie en mémoire et vérifier la disponibilité avant de reprendre |

## 6. Exploitation isolée et retour arrière

Le test autonome `python test039.py` installe les tables sur son propre PostgreSQL éphémère. Sur une copie isolée existante, vérifier la cible hors production, les tables 008B, 030 et 033 et l’opérateur 035. L’API et l’opérateur partagent le secret privé 035 déjà configuré. Le nom de base attendu est `honoua_tracking_mvp_postgres`. Le nom seul ne garantit pas l’isolation. Ne jamais viser une base active.

1. Suspendre les écritures sur la copie et conserver un instantané. Le propriétaire du schéma applique `migration039.sql` avec arrêt à la première erreur. La transaction refuse une seconde installation active. Si l’identité SQL du service est distincte, lui accorder uniquement USAGE sur tracking_039 et les droits de lecture/écriture nécessaires sur ses trois tables. Le rôle opérateur 035 qui révoque doit pouvoir supprimer le brouillon via le déclencheur.
2. Les brouillons consommés, révoqués ou abandonnés sont retirés. Une invitation expirée bloque aussitôt la reprise. La purge physique des expirés s’effectue à la migration et peut être répétée en maintenance privée avec le DELETE final du fichier. Aucun ordonnanceur n’est installé.
3. Pour revenir en arrière, arrêter 039, exécuter `rollback039.sql` sur cette même copie et rétablir les sources 035. Le script retire les deux déclencheurs et renomme le schéma en `tracking_039_archive`. Les comptes, références de catalogue et publications compatibles 030 restent disponibles. Le retour arrière ne révoque aucun compte. Conserver les mêmes restrictions sur l’archive privée.
4. Pour reprendre, réappliquer `migration039.sql` puis le code 039. Relire les profils après une modification sous 030. Le retour arrière des sources peut aussi s’effectuer avec `git apply -R --check TRACKING-039.patch` puis `git apply -R TRACKING-039.patch` sur une copie propre du commit livré. Aucun de ces gestes ne déclenche un déploiement.

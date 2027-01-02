# Honoua · 059 | Qualification isolée du suivi des visiteurs

**Destination du guide** — responsable de la qualification Render. Aucune action distante n’a été exécutée sur les applications. Ces instructions concernent uniquement une future recette autorisée par le QG.

## 1. Choisir les cibles

Utiliser le commit final indiqué dans le rapport, commun au Frontend et au Backend, branche `honoua-analytics-integration-059` du dépôt `louchard/honoua_api`. Ne pas déployer le commit Backend intermédiaire seul. Relever avant tout changement les commits, paramètres, réécritures et identifiants des cibles isolées.

| Cible relevée au prévol 058 | Utilisation |
| --- | --- |
| `honoua-tracking-mvp-api` · `srv-dcla8nd9el5s73e3qfgg` | API isolée 053. Confirmer l’identité du service et de sa base avant toute opération. |
| `https://honoua-jn-recette-053-front-kxly.onrender.com` | Administration JN existante pour la lecture. Ne pas y héberger l’application publique. |
| `ORIGINE_QA` | Origine HTTPS canonique du site statique isolé du dépôt `honoua_api`. Elle reste à désigner. Aucun site compatible n’était identifié par 058. |

Laisser intacts `honoua-front`, `app.honoua.com`, M9, M015, A07 actif et les services partenaires. Ne pas réaffecter un service ni créer de ressource dans le cadre de 059. Si le site isolé manque, suspendre uniquement l’étape distante et demander sa désignation.

## 2. Contrôler le schéma et l’API avant le Frontend

1. Depuis le réseau privé du banc isolé, vérifier l’identité du PostgreSQL 053. Le seul nom de base ne suffit pas pour l’identifier. Procéder avec les accès existants et sans ouvrir de connexion publique.
2. Confirmer la présence de `tracking_analytics_043.events`, noter son nombre de lignes, vérifier la colonne `surface` et l’index `events_surface_056_idx`. Le script `verify059.sql` opère en lecture seule. S’il réussit, ne pas refaire de migration. S’il manque seulement les ajouts 056, après autorisation séparée du QG pour cette base, exécuter `migration056.sql` du commit final puis `verify059.sql`, avec arrêt sur erreur. En cas de divergence de structure ou d’absence de 043, s’arrêter. Aucune nouvelle migration 059.
3. Vérifier que les lignes historiques sont conservées. Les événements antérieurs sans surface prennent `unknown`. Ne pas les réattribuer. Ne lancer aucune purge.
4. Conserver la commande existante du service 053 qui charge `app.main:app`, sa connexion privée isolée et les paramètres de l'émetteur JN. Maintenir les valeurs privées de `TRACKING_ANALYTICS_PEPPER` et `TRACKING_JN_BRIDGE_SECRET` (au moins 32 octets chacune) ainsi que `TRACKING_JN_BRIDGE_ISSUER`. Une rotation du pepper romprait le rapprochement avec les pseudonymes existants. Ne copier aucune de ces valeurs vers le site statique.
5. Pour la lecture Directeur, conserver dans `HONOUA_ALLOWED_ORIGINS` l’origine exacte de l’administration 053 et les autres origines de lecture déjà autorisées. La collecte dispose de son propre CORS. Ne pas élargir `HONOUA_CONSUMERS_ORIGIN`.

### Variables du Backend

Remplacer chaque `<ORIGINE_QA>` par la même origine HTTPS du site public de test, en minuscules, sans slash final, chemin, requête, fragment, identifiants ou joker. Renseigner les deux valeurs explicitement. Les chevrons ne font pas partie des valeurs.

```dotenv
TRACKING_ANALYTICS_APP_RECIPE_ORIGIN=<ORIGINE_QA>
TRACKING_ANALYTICS_ALLOWED_ORIGINS=<ORIGINE_QA>
```

La paire ci-dessus limite une recette neuve au seul site QA. Si le banc doit conserver des origines déjà habilitées, ajouter uniquement celles-ci, séparées par une virgule. Voici la valeur complète quand les trois l’étaient déjà.

```dotenv
TRACKING_ANALYTICS_ALLOWED_ORIGINS=https://app.honoua.com,https://honoua-m9-frontend.onrender.com,https://honoua-m015-frontend.onrender.com,<ORIGINE_QA>
```

L’origine de recette et `https://app.honoua.com` sont associées à `app_honoua`. Les autres origines gardent respectivement `jn_m9` et `jn_m015`. Retirer un hôte de la liste retire son accès à la collecte sans changer l’association prévue dans le code. Une liste invalide, une origine QA absente de la liste ou une tentative de redéfinir une origine fixe bloque la collecte en 503. Le HTTP sans TLS est réservé à la boucle locale.

## 3. Construire le site public isolé

| Paramètre | Valeur |
| --- | --- |
| Dépôt et branche | `louchard/honoua_api` · `honoua-analytics-integration-059` |
| Racine | Racine du dépôt |
| Variable publique de construction | `HONOUA_TELEMETRY_URL=https://honoua-tracking-mvp-api.onrender.com/tracking/admin/analytics/events` |
| Commande depuis un répertoire de travail propre | `python3 build059.py` |
| Dossier à servir | `dist059` |

La construction exige une sortie vide et génère `js/recipe059.js` avant `honoua-core.js` sur les quatre écrans. Ne pas publier directement `app/static`. L’absence de la variable désactive l’émission à la construction. Le navigateur doit recevoir la version fraîche de la configuration et du script. Contrôler le cache. La politique de sécurité de cette copie bloque les ressources distantes, y compris les polices et illustrations externes, sauf le chemin Analytics prévu.

Le panier et la recherche restent sur la même origine que le site via `/api/`. Pour une recette métier complète, relayer côté serveur les seuls chemins nécessaires vers une API strictement isolée disposant du catalogue fictif et des tables A01. Conserver le chemin, la méthode, les en-têtes métier et le corps. Ne pas effectuer de redirection navigateur.

| Chemins à relayer | Méthodes |
| --- | --- |
| `/api/v1/co2/product/{ean}` | GET |
| `/api/anonymous-sessions` et `/api/anonymous-sessions/current` | POST et DELETE respectivement |
| `/api/cart/history` | GET et POST |

Vérifier cette dépendance sur le banc avant de tester les fiches et le panier. La présence de l’API métier fictive sur 053 n’a pas été vérifiée à distance. En local, le serveur de test distribue les pages et transmet ces routes directement à l’application réelle FastAPI. Ne jamais utiliser un service de production comme solution de repli.

## 4. Recette après autorisation distincte

1. Charger la version Backend sur le banc autorisé puis vérifier la version réellement servie. Contrôler OPTIONS sur `/tracking/admin/analytics/events` depuis le site de recette. Attendre 200, origine exacte et POST. Ne pas réutiliser les origines de l’administration pour collecter.
2. Publier uniquement la copie statique isolée. Depuis un profil vierge, ouvrir `/?utm_source=LinkedIn`. Vérifier deux POST JSON en 201, pour `session_start` et `page_view`, source `linkedin`. Naviguer vers ScanImpact, rechercher le produit de test, vérifier fiche et panier. Dans un second profil vierge sans campagne, contrôler une autre session et la source `direct`.
3. Rapprocher les écarts de compteurs avant/après sur la surface `app_honoua`. Rejouer le même corps depuis la même origine, attendre 200 et le même identifiant serveur. Modifier la page en gardant la clé, attendre 409. Une origine interdite reçoit 403, une surface contradictoire 422. L’onglet Réseau permet de distinguer le refus du prévol de celui du POST.
4. Depuis le portail de recette 053, utiliser le login Directeur JN existant. Vérifier les filtres, les lignes de session, les exports CSV/XLSX et le silence de la collecte en administration. Ne pas publier de jeton, de capture contenant les en-têtes privés ou de trace réseau brute.
5. Consigner les deux SHA déployés et les résultats des contrôles. Arrêter la qualification au premier appel à une cible non isolée, doublon ou anomalie d’habilitation.

## 5. Retour arrière sans perte d’événements

1. Désactiver le site de recette ou retirer `HONOUA_TELEMETRY_URL`, reconstruire et rafraîchir le cache du site isolé. Vérifier l’absence de POST sur deux pages. En cas d’urgence, retirer simultanément la liaison QA et l’origine QA de la liste côté serveur. Si aucune autre origine ne doit être autorisée, la liste vide ferme la collecte en 503.
2. Restaurer les versions et valeurs initiales relevées au prévol de la cible. La référence API observée en 058 était `6bf59e275f7717a9eaec480cf578683b361b8d87`. Confirmer la version effective avant de la retenir. Pour une nouvelle cible statique sans précédent, la laisser désactivée. Ne jamais remettre en service une copie A07 pointant vers la production.
3. Conserver la table, la colonne, l’index et le pepper. Ne pas exécuter `rollback056.sql` sur le banc persistant. Il retire le champ de provenance. Contrôler les décomptes par surface et les exports après arrêt des envois. Le test 059 vérifie l’égalité de toutes les lignes avant et après désactivation.
4. Aucun changement de `main` à annuler. Pour retirer le code de la branche, revenir au parent 056 dans une autre copie de travail ou inverser les deux commits du plus récent au plus ancien après accord du QG.

## 6. Reproduction locale

Utiliser un espace Linux jetable sans configuration distante, un utilisateur non-root et Python 3.12. Les scripts créent chacun leur cluster PostgreSQL temporaire sur 127.0.0.1. Ne jamais lancer ces tests sur un serveur hébergé. Les identifiants de test sont générés en mémoire. Le script hérité 056 teste aussi le retrait et la réapplication de sa colonne sur son propre cluster jetable.

Installer les dépendances du dépôt dans un environnement local dédié et prévoir `pgserver`, Playwright Python avec Chromium, ReportLab et Pillow. Consulter `PREUVES-059.txt` pour les versions observées. Rendre accessible le commit A07 par Git, ou fournir à `test059.py` le chemin du fichier d’origine `app/static/js/honoua-core.js` en argument. L’empreinte du fichier est contrôlée.

Pour la preuve visuelle complémentaire, utiliser les sources intactes de `louchard/honoua-jumeau-numerique-beta` au commit `3fac7b583096e5aff23d55a0fdb82b97ea839b7d`, sous `m9/m4-r2b/frontend`, avec React et React DOM 19.0.0 et esbuild 0.24.0 dans `node_modules`. Le test vérifie les sept fichiers du panneau 044 et de ses dépendances. Une origine locale dédiée sert le composant avec une assertion signée issue du compte éphémère. Le test signale explicitement l’absence du panneau si sa source n’est pas fournie.

```bash
python test056.py
export FRONTEND_044=/chemin/local/vers/m9/m4-r2b/frontend
mkdir -p preuves059
export PROOF_DIR_059="$PWD/preuves059"
python test059.py
```

Les variables facultatives `CHROMIUM_EXECUTABLE` et `NODE_PATH` permettent de désigner le binaire et le dossier de modules existants. Le deuxième navigateur lit une mire QR vidéo produite sur place. Les appels HTTP, la détection ZXing, les traitements métier, la signature et la persistance ne sont pas remplacés.

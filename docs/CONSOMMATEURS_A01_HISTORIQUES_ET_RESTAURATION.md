# CONSOMMATEURS-A01 — Historiques et restauration

Date de contrôle : 13 décembre 2026, heure de Paris.

## 1. Sauvegarde contrôlée

Fichier : honoua_api_pgdata.tar.gz

- taille : 6 831 657 octets ;
- SHA-256 calculé : 6ed1f433e75ca1f6fa89271144d6c53846614a478a11b418f074f4f40587aec3 ;
- SHA-256 du manifeste : identique ;
- format : répertoire physique PostgreSQL 15 ;
- état du cluster dans la sauvegarde : in production, avec un ancien postmaster.pid.

### Distinction des preuves

1. **Intégrité du fichier : PASS.** L'empreinte correspond au manifeste et l'archive est lisible.
2. **Restauration réellement exécutée : PASS avec récupération après arrêt non propre.** Une copie temporaire a été ouverte avec PostgreSQL 15.5, uniquement sur 127.0.0.1. PostgreSQL a exécuté sa récupération WAL automatique puis a accepté les connexions. L'original archivé n'a pas été modifié.
3. **Validation applicative PostgreSQL : PASS sur une base de test séparée.** La migration A01 et le Backend ont été exécutés dans honoua_a01_test, créée dans le cluster restauré. Ce résultat ne vaut pas validation de la production.

## 2. Contenu constaté dans la sauvegarde

Base applicative : honoua.

Six tables applicatives ont été trouvées :

- public.emission_factor ;
- public.leaderboard_monthly ;
- public.notification_preferences_legacy ;
- public.product ;
- public.products ;
- public.user_notification_preferences.

La sauvegarde ne contient ni co2_cart_history, ni emission_calculations. Elle est donc antérieure à ces structures ou provient d'un état où elles n'étaient pas présentes. Elle ne permet pas de mesurer les écritures récentes ni de valider les 61 paniers fictifs préparés ultérieurement dans l'environnement de recette.

## 3. Source de référence et séparation des historiques

### honou.co2_cart_history — source de référence des paniers

Cette table contient une ligne par panier CO2 validé avec les totaux déjà calculés par la méthode carbone existante. A01 ajoute l'identité anonyme, la clé d'idempotence et l'empreinte de requête sans modifier les valeurs carbone.

### public.emission_calculations — événements techniques distincts

Cette structure décrit des calculs par produit/facteur (emissions_gco2e, quantité, facteur, session et méthode). Elle n'est ni fusionnée ni copiée dans l'historique des paniers.

### Structure A53 historique

db/migrations/A53_create_co2_cart_history.sql crée une table non qualifiée avec validated_at, period_month et period_week. Le routeur au commit de référence utilisait au contraire honou.co2_cart_history avec created_at, period_type et period_label.

A01 crée explicitement la table canonique dans le schéma honou si elle est absente. Une éventuelle table historique public.co2_cart_history reste intacte ; aucun rattachement ou transfert automatique n'est réalisé.

## 4. Absence apparente d'écritures récentes

### Causes démontrées dans le code de référence

- POST /emissions/calc peut retourner 503 ou 501 Not implemented avant toute écriture. Ce chemin ne peut donc pas alimenter public.emission_calculations au commit audité.
- app/static/js/suivi-co2.js désactive explicitement le chargement distant de l'historique avec __SUIVI_CO2_HISTORY_DISABLED = true. Cela explique une absence de lecture depuis cette page, pas une absence d'écriture.
- Le Frontend de validation du panier envoie X-Honoua-User-Id et aucune clé d'idempotence. Il est incompatible avec le contrat sécurisé A01 tant que son raccordement n'est pas réalisé.
- La migration A53 historique et le routeur de référence ne décrivent pas la même table ni les mêmes colonnes.

### Ce qui n'est pas démontré

La sauvegarde contrôlée ne contient aucun des deux historiques et n'est pas un instantané récent de la production. Elle ne permet donc pas d'attribuer l'absence d'écritures en production à une cause unique. La présence effective de la route, le schéma actif et les journaux de production n'ont pas été contrôlés et ne doivent pas être déduits.

## 5. Validation PostgreSQL A01

Contrôles exécutés sur PostgreSQL 15.5 :

- états absent, invalide, expiré et révoqué ;
- refus de X-Honoua-User-Id ;
- écriture puis relecture ;
- répétition séquentielle sans doublon ;
- répétition simultanée sans doublon ;
- conflit de contenu pour une même clé ;
- isolation de deux identités ;
- conservation d'une ligne historique non rattachée ;
- stockage de l'empreinte du jeton uniquement ;
- erreur d'écriture explicite ;
- migration ascendante, retour arrière puis réapplication.

Résultat applicatif : **10/10 PASS**.

Le retour arrière initial A01.3, remplacé dans A01.4, a supprimé uniquement les objets A01 et ses colonnes additives. Les trois lignes de panier présentes avant le retour arrière ont été conservées, dont la ligne historique non rattachée.

## 6. Limites

- La copie restaurée est un répertoire physique capturé pendant que PostgreSQL était en fonctionnement ; la récupération WAL a réussi, mais ce format reste moins portable qu'un export logique contrôlé.
- La restauration exécutée concerne la sauvegarde fournie, pas une sauvegarde de la base de production au moment d'un futur déploiement.
- Aucun test, migration ou diagnostic n'a été exécuté sur la production.
## 7. Correctif final A01.4

Le script initial perdait les associations et les clés malgré la conservation des lignes. Seul le script final est livré. Il renomme les trois colonnes avec le préfixe a01_saved_ et conserve tables de session, index et contraintes. Le script ascendant rétablit les noms. Sur un nouveau cluster local 15.5, trois lignes dont deux associées ont traversé ce cycle avec la même empreinte du contenu ordonné par id. Test synthétique distinct de la restauration A01.3.

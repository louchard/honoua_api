# Retour arrière Auth Bridge 046

1. Arrêter le service Tracking isolé.
2. Restaurer le commit parent Backend 043 `e284401b2917649a3d9015e6c9806216a99f3198` ou appliquer `git apply -R --check TRACKING-046.patch`, puis `git apply -R TRACKING-046.patch` sur une copie propre.
3. Retirer `TRACKING_JN_BRIDGE_SECRET` de l’environnement isolé. Si la clé a été utilisée hors du banc, la révoquer et en générer une nouvelle côté fournisseur JN.
4. Redémarrer avec le contrat 043. Les événements `tracking_analytics_043` restent présents. Aucune migration ni suppression de données n’est nécessaire.
5. Vérifier la session Tracking Directeur 043, un refus partenaire 403 et un export protégé avant de rouvrir le service.

Le retour arrière ne touche ni M9, ni A07, ni la base de production.

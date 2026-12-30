# Retour arrière JN-ADMIN-TRACKING-JN-ASSERTION-047

1. Arrêter uniquement le service Tracking isolé.
2. Restaurer le commit Backend 046 `df9fdc72a8ab0c9e3784c9017f8b0bb987bcd4de` (ou appliquer le patch 047 en sens inverse sur une copie propre).
3. Retirer `TRACKING_JN_BRIDGE_ISSUER` de l’environnement isolé et, si la clé a été exposée hors du banc, révoquer puis régénérer `TRACKING_JN_BRIDGE_SECRET` chez le fournisseur JN et côté Tracking.
4. Redémarrer avec le contrat 046. Aucune migration, suppression d’événements ou modification de compte n’est requise.
5. Rejouer la session Tracking Directeur, le refus partenaire `403`, l’absence d’authentification `401` et un export protégé.

Le retour arrière ne touche ni M9, ni A07, ni la production.


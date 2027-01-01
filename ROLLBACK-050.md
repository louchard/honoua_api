# Retour arrière JN-ADMIN-JN-AUTH-ISSUER-050

1. Arrêter uniquement les services isolés concernés.
2. Restaurer le commit Backend 047 `ea3201bf0d585d8392f794fdf65136a69ba2760e` ou appliquer le patch 050 en sens inverse sur une copie propre.
3. Retirer `TRACKING_JN_BRIDGE_ISSUER` et `TRACKING_JN_BRIDGE_SECRET` des environnements isolés. Si une clé a quitté le périmètre, la révoquer et en générer une nouvelle.
4. Redémarrer avec le pont 047 ; aucune migration, suppression d’événements ou création de compte n’est nécessaire.
5. Rejouer l’authentification existante, le refus partenaire `403`, l’absence d’authentification `401`, l’expiration et l’export protégé.

Le retour arrière ne touche ni M9, ni A07, ni Render, ni la production.


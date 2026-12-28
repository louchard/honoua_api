# Honoua Tracking • Destinations Producteur
Après connexion, si GET /tracking/phase1/me renvoie role égal à producer, appeler GET /tracking/phase1/destinations avec Authorization Bearer et le jeton de session. Aucun paramètre ni identifiant d’organisation à transmettre.

200 renvoie directement un tableau JSON trié par display_name puis id. Chaque objet contient exclusivement id (chaîne), display_name (chaîne) et role (store). Afficher display_name, utiliser id comme valeur de sélection même en cas d’homonymie. Tableau vide : signaler qu’aucun magasin n’est disponible et désactiver l’expédition. Ne pas conserver la liste après déconnexion.

Le périmètre couvre les magasins Tracking actifs, avec compte, organisation et partenaire magasin cohérents, y compris dans une autre organisation. La version 011 ne définit pas de liste bilatérale d’accords commerciaux. Aucun accès aux stocks ou historiques n’est accordé par cette liste.

POST /tracking/partners/{partner_id}/shipments avec le même jeton. partner_id provient de /me.id du producteur. Dans le corps JSON, renseigner destination_id avec l’id sélectionné, product_id avec l’identifiant du produit, qr_codes avec un tableau de 1 à 500 codes uniques et idempotency_key avec une clé stable de 8 à 180 caractères pour une même opération. Conserver cette clé lors d’une reprise identique. Succès 201 avec id, status, expected_count et event_id.

401 demande une reconnexion. 403 signale un refus de droits ou de destination. Si le magasin a été désactivé, recharger la liste et demander une nouvelle sélection. Ne pas forcer de rôle depuis le navigateur.

## Rejeu et retour arrière
Sous Linux non root, Python 3.12 en environnement virtuel, installer requirements-008q.txt et exécuter python test011.py. Ce banc 011 étendu crée uniquement un cluster local jetable. Ne pas lancer sur Render.
Après accord QG, désactiver la sélection Frontend dépendante de 020 puis annuler le commit par git revert ou restaurer la révision 011 eecb5d69df8f22c425a4d304d41fc9d6965e8410. Vérifier /me et les expéditions existantes. Aucune opération SQL requise. Les expéditions déjà enregistrées sont conservées.

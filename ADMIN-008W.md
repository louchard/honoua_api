# Honoua • Récupération 008W
Réservé au service honoua-tracking-mvp-api et à son PostgreSQL isolé. Après GO uniquement. Aucun accès SQL externe, aucun besoin de retrouver l’UUID 008Q. Le registre de création est obligatoire. Une anomalie bloque la transaction sans déduction à partir des seuls noms.

## Préparation
1. Conserver la commande et la révision précédentes. Prévoir une fenêtre sans trafic, y compris anciennes instances et connexions en cours. Vérifier la cible 008Q, le nom court interne, le droit de créer public.tracking_008w_log et les droits sur les tables 008Q. Retirer toute variable TRACKING_008Q_ et éviter toute commande de création. Le service doit installer requirements.txt.
2. Dans un coffre approuvé, générer une nouvelle valeur UUID v4 canonique en minuscules pour la demande et une clé aléatoire de 32 octets représentée par 64 caractères hexadécimaux minuscules. Ne jamais utiliser un mot de passe humain. Conserver ces deux éléments ensemble au coffre. Créer une seconde clé indépendante au même format pour le fichier privé local. Ne jamais envoyer cette seconde clé à Render.
3. Après autorisation, sélectionner le commit 008W et la commande python -m tracking008w depuis la racine. Configurer ensemble trois variables privées Render uniquement sur l’API isolée.

| Variable | Valeur |
|---|---|
| TRACKING_008W_ACTION | recover |
| TRACKING_008W_REQUEST | nouvel UUID de demande |
| TRACKING_008W_KEY | première clé du coffre |

## Contrôle et remise
Le statut 008W completed est suivi d’un bordereau chiffré contenant uniquement les six identifiants. Copier uniquement le bloc chiffré en lieu privé. Si nécessaire, rejouer strictement la même demande avec la même clé. Le statut consumed restitue un nouveau bordereau pour les mêmes comptes sans nouvelle rotation. En cas de refus, vérifier la cible et la demande avant toute reprise. Ne jamais renouveler REQUEST pour résoudre une simple perte du bordereau.

Sur un poste privé, avec les dépendances du commit, dans un répertoire protégé hors dépôt et hors synchronisation, lancer python /chemin/vers/private008w.py save puis saisir dans les invites masquées la seconde clé, REQUEST, la première clé et le bloc chiffré. Le fichier 008W.private est créé chiffré sans écrasement. Lancer python /chemin/vers/private008w.py read avec la seconde clé et un rôle parmi producer, transformer, wholesaler, store, restaurateur, director_jn. L’identifiant et le mot de passe apparaissent uniquement dans le terminal privé. Désactiver toute capture, journalisation et partage d’écran. Transférer chaque fiche dans le coffre et partager par invitation nominative expirante avec MFA. Aucun secret par courriel, ticket ou chat.

Vérifier six connexions et /tracking/phase1/me en HTTPS sans journaliser les corps ni les jetons. Vérifier les refus hors rôle et les sessions précédentes. Retirer les trois variables du fournisseur puis contrôler 008W off. Leur retrait du processus est automatique. L’accès aux variables Render équivaut à une habilitation administrative.

## Retour arrière
Dans les 24 heures suivant la transaction, si les anciens accès restent sûrs, reprendre la même REQUEST et la même KEY, avec ACTION égale à rollback. Toujours arrêter le trafic avant rotation. Attendre rolled-back ou already-rolled-back. Les six empreintes précédentes sont restaurées et les sessions invalidées restent invalides. Vérifier, retirer les trois variables, rétablir si autorisé la commande et la révision précédentes sans variables 008Q. Un retour de code seul ne rétablit aucun accès. Le registre est conservé. Une rotation ultérieure empêche de restaurer un état périmé. Au-delà de 24 heures, la restauration applicative est refusée. La sauvegarde chiffrée reste stockée jusqu’à la prochaine rotation ou restauration. Après remise et clôture de la fenêtre, conserver les fiches finales au coffre et détruire la clé de récupération conformément aux règles internes. Si une clé est compromise, effectuer une nouvelle rotation autorisée avec une nouvelle demande et une clé indépendante.

## Banc
Sous Linux, Python 3.12 non root, installer requirements-008q.txt et cryptography==50.0.0 puis exécuter python test008w.py. Le banc initialise et détruit un cluster local jetable. Ne pas le lancer sur Render.

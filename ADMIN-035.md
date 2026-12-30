# Honoua Tracking • Invitations Phase 4

## Procédure de qualification pour l’opérateur Render

Utiliser le seul candidat 035 validé par le QG, à la racine du dépôt Backend. Réserver ces commandes à l’environnement Tracking isolé. Rien ne se lance au démarrage de l’API. Ne jamais utiliser un service de production, M9 ou A07. Aucune intervention sur le poste de Guillaume.

### Avant toute écriture

1. Confirmer le commit de l’API et de l’outil d’administration. Le Backend précédent ne peut pas consommer les invitations 035. Vérifier le point de retour, les droits et la sauvegarde autorisée avant toute initialisation.
2. Utiliser un terminal privé Linux de l’opérateur habilité, dans un environnement temporaire chiffré, hors dépôt et hors synchronisation. Prévoir Python 3.12, les dépendances du dépôt et un répertoire temporaire privé accessible à cet opérateur. Les fichiers de remise sont locaux à cet environnement. Éviter les jobs sans accès aux fichiers générés. Désactiver capture, traçage, journalisation de corps HTTP, débogage SQL et archivage automatique.
3. Injecter les variables du tableau depuis le coffre autorisé. Vérifier que les deux connexions visent le même PostgreSQL isolé. Prévoir SELECT sur les tables vérifiées, INSERT et UPDATE sur le registre pour la commande, SELECT et UPDATE pour l’API en plus des droits 030. Seule l’initialisation peut demander des droits de création.

| Variable | Où | Usage |
|---|---|---|
| `TRACKING_DATABASE_URL` | Opérateur | Connexion PostgreSQL Tracking. Hôte et nom de base limités au banc 008Q. Préférer le nom DNS externe correspondant au certificat. |
| `TRACKING_INVITATION_PEPPER` | Opérateur et API | Même secret aléatoire privé, au moins 32 octets sans espace périphérique. Aucune valeur par défaut. |
| `DATABASE_URL` | API existante | Connexion habituelle du Backend. Si elle est également présente chez l’opérateur, la commande contrôle la cible. |
| `PGSSLROOTCERT` | Opérateur, si nécessaire | Chemin local du certificat racine approuvé. La valeur par défaut utilise le magasin système de libpq récent. |

La commande impose TLS `verify-full`. Les paramètres d’URL autres que `sslmode=verify-full` sont refusés pour la connexion opérateur. Ne pas assouplir les contrôles si le certificat ou le nom ne correspond pas. Le service autorisé, s’il fournit `RENDER_SERVICE_ID`, est celui de Tracking 008Q. Le rôle d’administration dépend des droits d’accès privés au terminal, aux secrets et à PostgreSQL.

### Contrôler et émettre

Exécuter `python invite033.py status` pour consulter le lot par défaut. Une liste vide signifie qu’il n’existe pas encore. En cas d’échec, vérifier en privé la cible, la chaîne TLS, le schéma et les permissions. Un échec ne prouve pas qu’il manque une table.

Si le schéma 030 ou 033 manque et que l’initialisation est autorisée, exécuter `python invite033.py init`. Les tables de comptes Phase 1 sont prérequises. La commande charge les migrations existantes en une transaction, conserve les tables présentes et refuse une paire 030 partielle. Relire le statut. Aucune migration supplémentaire 035.

La seule commande d’émission du lot de recette est la suivante.

```sh
python invite033.py issue-all
```

Le code de sortie 0 et cinq lignes `pending` attestent un lot disponible. La sortie JSON contient les identifiants techniques, rôles, états et échéances UTC. Le champ `private_directory` indique le dossier local seulement lors de la création. Il ne contient pas les jetons. Un échec sort avec un code non nul.

| Fichier privé | Rôle du registre | Clé unique dans `specifics` |
|---|---|---|
| producer.json | producteur | production_type |
| wholesaler.json | grossiste | distribution_area |
| transformer.json | transformateur | process_type |
| restaurateur.json | restaurateur | cuisine_type |
| store.json | magasin | store_format |

Transférer chaque fichier directement dans un coffre à destinataire unique avant de fermer l’environnement. Le dossier 0700 contient cinq fichiers 0600 en clair. Chacun porte les valeurs synthétiques `email`, `business_id` et le secret `invitation`. Limiter le partage à une consultation et à l’échéance restante. Détruire les copies temporaires après confirmation, y compris les restes d’une opération interrompue. Aucun jeton dans le chat, une URL, une capture, un journal, Git, une archive ou un courriel en clair. Ne joindre aux preuves que les identifiants, rôles, états et échéances.

### Recette et reprise

Utiliser les données de chaque fichier dans le formulaire 031 et un mot de passe de test distinct choisi dans le coffre. Vérifier successivement `POST /tracking/phase4/accounts` (201), `POST /tracking/phase4/sessions` (201), `GET /tracking/phase1/me` (200, rôle attendu), puis `status` (cinq états `consumed`). Aucun rôle ne doit être transmis au serveur. Tester également une identité différente (403), le rejeu (409) et le refus sans session (401). Ne pas communiquer les secrets dans les preuves.

Le lot par défaut est stable. Une relance ne change ni jetons, ni échéances, ni états et ne restitue jamais de nouveau les fichiers. Après interruption, consulter le statut. Un lot déjà enregistré dont la remise est perdue doit être révoqué avant toute nouvelle émission autorisée. Un lot distinct se demande avec `--batch UUID` sur la même commande. Utiliser un nouvel UUID réservé à cette recette. Les identités fictives changent avec le lot. Garder cet UUID pour le statut et le retour arrière.

### Révocation et retour arrière

- Une invitation se révoque avec `python invite033.py revoke UUID_INVITATION`.
- Pour annuler le lot par défaut, exécuter `python invite033.py rollback`. Pour un lot nommé, ajouter `--batch UUID` à `rollback` et à `status`. Relire le statut. Seules les invitations encore actives de ce lot passent à `revoked`. Ces opérations sont rejouables et ne demandent pas le pepper.
- Les invitations consommées, les profils, les organisations, les sessions et les lots voisins restent intacts. Toute suspension d’un compte déjà créé relève d’une opération distincte. Un retour de version ne ferme pas ses sessions.
- Pour revenir au code antérieur après autorisation, suspendre les inscriptions, révoquer les lots en attente et restaurer le commit parent `262949ef6ddf1f909e2d49e40b79085b4f4d6d5b`. Conserver les données. Ne pas réactiver l’ancienne clé 030, qui pourrait rendre d’anciens codes de nouveau valables. Ne pas relancer l’émetteur historique. Le script SQL 033 protège une table non vide et ne fait pas partie du retour arrière courant.

Les anciennes lignes 033 sans liaison d’identité restent en base. Elles ne peuvent pas servir à l’inscription 035. Les codes autonomes 030 sont également refusés. Si une invitation antérieure était en circulation, prévenir son destinataire et organiser une nouvelle émission autorisée. Les comptes existants continuent d’utiliser leurs sessions habituelles.

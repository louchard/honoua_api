# TRACKING-PHASE4-BE-INVITATIONS-033
Mécanisme privé pour cinq invitations Tracking isolées, valables 24 heures. Aucun endpoint public et aucune écriture M9, A07 ou production.
## Fichiers
- `migration033.sql` table additive et index actif
- `invite033.py` CLI opérateur interactive, variables privées uniquement
- `rollback033.sql` rollback prudent refusé si l'audit est utilisé
- `test033_static.py` contrôles de sécurité statiques
## Sécurité
Les jetons sont générés avec `secrets`, stockés uniquement sous forme de hash avec pepper privé, et ne sont jamais journalisés par l'application. La sortie exige un TTY et doit être remise à Render hors chat.
## Qualification
Contrôles statiques locaux PASS. Génération réelle et qualification PostgreSQL/Render NON EXÉCUTÉES faute d'accès autorisé au banc isolé.
## Transmission
Appliquer la migration dans le PostgreSQL Tracking isolé, définir les deux variables privées Render, exécuter `python invite033.py issue-all` depuis une session privée, transmettre séparément les jetons, puis tester expiration, révocation, réutilisation et isolation.
## Décision
GO sous réserve de qualification PostgreSQL isolée et remise privée des jetons. Aucun secret n'est inclus dans Git, le rapport ou l'archive.
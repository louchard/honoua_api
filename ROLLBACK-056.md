# Retour arrière 056

rollback056.sql supprime l’index et la colonne additive surface de
tracking_analytics_043.events, sans supprimer les lignes d’événements. La
migration 056 peut ensuite être réappliquée après une validation du schéma.

Le banc vérifie que le nombre de lignes reste identique avant et après le
rollback, puis après la réapplication. Les valeurs de surface sont une donnée
ajoutée par 056 et reviennent à unknown après un rollback destructif de cette
colonne. Les événements, pseudonymes et données 043 restent conservés.

Aucun rollback distant n’a été exécuté.

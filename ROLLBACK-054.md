# Retour arrière 054

Le retour arrière reprend rollback043.sql. Il renomme le schéma actif en
tracking_analytics_043_archive et conserve les événements. La migration
migration043.sql réactive ensuite le schéma à partir de cette archive.

Le banc 054 vérifie les trois états suivants :

1. table absente avant l’application de la migration existante ;
2. table et schéma présents après migration ;
3. archive présente après rollback, puis table réactivée avec le même nombre
   d’événements.

Aucun rollback distant n’a été exécuté. Toute opération Render doit être
réalisée uniquement après autorisation séparée du QG.

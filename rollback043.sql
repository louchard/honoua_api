-- Retour arrière réversible sur la copie isolée. Les événements sont archivés.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
  IF current_database() <> 'honoua_tracking_mvp_postgres' THEN
    RAISE EXCEPTION '043: base inattendue';
  END IF;
  IF to_regnamespace('tracking_analytics_043') IS NULL
     OR to_regnamespace('tracking_analytics_043_archive') IS NOT NULL THEN
    RAISE EXCEPTION '043: schéma actif absent ou archive déjà présente';
  END IF;
END $$;
DROP FUNCTION tracking_analytics_043.purge_before(timestamptz);
ALTER SCHEMA tracking_analytics_043 RENAME TO tracking_analytics_043_archive;
COMMIT;

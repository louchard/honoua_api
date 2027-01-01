-- JN-TRACKING-M9-BE-COLLECTE-056
-- Restore the pre-056 shape while keeping every event row.
BEGIN;
DO $$
BEGIN
  IF current_database() <> 'honoua_tracking_mvp_postgres' THEN
    RAISE EXCEPTION '056: base inattendue';
  END IF;
  IF to_regclass('tracking_analytics_043.events') IS NULL THEN
    RAISE EXCEPTION '056: table events absente';
  END IF;
  DROP INDEX IF EXISTS tracking_analytics_043.events_surface_056_idx;
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema='tracking_analytics_043'
      AND table_name='events' AND column_name='surface'
  ) THEN
    ALTER TABLE tracking_analytics_043.events DROP COLUMN surface;
  END IF;
END $$;
COMMIT;

-- JN-TRACKING-M9-BE-COLLECTE-056
-- Additive migration on the existing 043 analytics table.
BEGIN;
DO $$
BEGIN
  IF current_database() <> 'honoua_tracking_mvp_postgres' THEN
    RAISE EXCEPTION '056: base inattendue';
  END IF;
  IF to_regclass('tracking_analytics_043.events') IS NULL THEN
    RAISE EXCEPTION '056: migration 043 requise avant 056';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema='tracking_analytics_043'
      AND table_name='events' AND column_name='surface'
  ) THEN
    ALTER TABLE tracking_analytics_043.events
      ADD COLUMN surface text NOT NULL DEFAULT 'unknown'
      CHECK (surface IN ('app_honoua','jn_m9','jn_m015','unknown'));
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS events_surface_056_idx
  ON tracking_analytics_043.events(surface, occurred_at);
COMMIT;

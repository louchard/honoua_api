-- Run internally against the isolated Tracking QA database only.
-- No account, payload, identifier or secret is returned.
BEGIN TRANSACTION READ ONLY;
SET LOCAL search_path = pg_catalog;
DO $$
BEGIN
  IF current_database() <> 'honoua_tracking_mvp_postgres' OR
     to_regclass('tracking_analytics_043.events') IS NULL THEN
    RAISE EXCEPTION '059: base ou table inattendue';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema='tracking_analytics_043' AND table_name='events'
      AND column_name='surface' AND data_type='text' AND is_nullable='NO'
      AND column_default LIKE '%unknown%'
  ) THEN
    RAISE EXCEPTION '059: colonne surface non conforme';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_index
    WHERE indrelid='tracking_analytics_043.events'::regclass
      AND indexrelid=to_regclass('tracking_analytics_043.events_surface_056_idx')
      AND indisvalid AND indisready
      AND pg_get_indexdef(indexrelid) LIKE '%(surface, occurred_at)'
  ) THEN
    RAISE EXCEPTION '059: index de surface non conforme';
  END IF;
  IF EXISTS (
    SELECT 1 FROM tracking_analytics_043.events
    WHERE surface NOT IN ('app_honoua','jn_m9','jn_m015','unknown')
  ) THEN
    RAISE EXCEPTION '059: surface inconnue';
  END IF;
END $$;
SELECT surface, count(*) AS events, count(*) FILTER (WHERE event_type='page_view') AS page_views
FROM tracking_analytics_043.events GROUP BY surface ORDER BY surface;
COMMIT;

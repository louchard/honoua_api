-- JN-ADMIN-TRACKING-BE-043, PostgreSQL Tracking isolé uniquement.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
  IF current_database() <> 'honoua_tracking_mvp_postgres' THEN
    RAISE EXCEPTION '043: base inattendue';
  END IF;
  IF to_regnamespace('tracking_analytics_043') IS NOT NULL THEN
    RAISE EXCEPTION '043: schéma déjà actif';
  END IF;
  IF to_regnamespace('tracking_analytics_043_archive') IS NOT NULL THEN
    ALTER SCHEMA tracking_analytics_043_archive RENAME TO tracking_analytics_043;
  ELSE
    CREATE SCHEMA tracking_analytics_043;
    CREATE TABLE tracking_analytics_043.events (
      event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      dedupe_key char(64) NOT NULL UNIQUE,
      fingerprint char(64) NOT NULL,
      occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
      session_key char(64) NOT NULL CHECK (session_key ~ '^[0-9a-f]{64}$'),
      visitor_key char(64) NOT NULL CHECK (visitor_key ~ '^[0-9a-f]{64}$'),
      event_type text NOT NULL CHECK (event_type IN (
        'session_start','page_view','navigation','product_search','product_view',
        'qr_scan','cart_add','guidance_start','error','abandonment','session_end'
      )),
      page text CHECK (page IS NULL OR length(page) BETWEEN 1 AND 160),
      from_screen text CHECK (from_screen IS NULL OR length(from_screen) BETWEEN 1 AND 160),
      to_screen text CHECK (to_screen IS NULL OR length(to_screen) BETWEEN 1 AND 160),
      source text NOT NULL DEFAULT 'direct' CHECK (source ~ '^[a-z0-9][a-z0-9_.-]{0,63}$'),
      device text NOT NULL CHECK (device IN ('desktop','tablet','mobile','unknown')),
      browser text NOT NULL CHECK (length(browser) BETWEEN 1 AND 80),
      role text NOT NULL CHECK (role ~ '^[a-z][a-z0-9_]{0,39}$'),
      journey text NOT NULL CHECK (journey ~ '^[a-z0-9][a-z0-9_.-]{0,63}$'),
      organization_id varchar(36),
      data jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(data)='object'),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX events_occurred_043_idx ON tracking_analytics_043.events(occurred_at);
    CREATE INDEX events_session_043_idx ON tracking_analytics_043.events(session_key, occurred_at);
    CREATE INDEX events_filters_043_idx ON tracking_analytics_043.events(source, device, role, journey, occurred_at);
  END IF;
END $$;

REVOKE ALL ON SCHEMA tracking_analytics_043 FROM PUBLIC;

CREATE OR REPLACE FUNCTION tracking_analytics_043.purge_before(cutoff timestamptz)
RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, tracking_analytics_043 AS $$
DECLARE removed bigint;
BEGIN
  IF cutoff IS NULL OR cutoff >= clock_timestamp() THEN
    RAISE EXCEPTION 'cutoff doit être antérieur à maintenant';
  END IF;
  DELETE FROM tracking_analytics_043.events WHERE occurred_at < cutoff;
  GET DIAGNOSTICS removed = ROW_COUNT;
  RETURN removed;
END $$;
COMMIT;

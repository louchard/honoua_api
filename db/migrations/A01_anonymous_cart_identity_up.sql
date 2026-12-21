BEGIN;

CREATE SCHEMA IF NOT EXISTS honou;

-- Canonical basket history used by /api/cart/history.  This table is kept
-- separate from public.emission_calculations (per-product calculation events)
-- and from any legacy public.co2_cart_history table.
CREATE TABLE IF NOT EXISTS honou.co2_cart_history (
    id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NULL,
    period_type VARCHAR(16) NOT NULL,
    period_label VARCHAR(16) NOT NULL,
    total_co2_g INTEGER NOT NULL,
    nb_articles INTEGER NOT NULL,
    nb_distinct_products INTEGER NOT NULL,
    total_distance_km NUMERIC(10,2) NOT NULL,
    days_captured_by_tree NUMERIC(10,2) NOT NULL,
    tree_equivalent NUMERIC(10,2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS honou.anonymous_subjects (
    id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS honou.anonymous_session_tokens (
    id UUID PRIMARY KEY,
    subject_id UUID NOT NULL REFERENCES honou.anonymous_subjects(id) ON DELETE CASCADE,
    token_hash CHAR(64) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NULL,
    last_used_at TIMESTAMPTZ NULL,
    CONSTRAINT anonymous_session_token_dates_ck
        CHECK (expires_at > created_at AND (revoked_at IS NULL OR revoked_at >= created_at))
);

CREATE INDEX IF NOT EXISTS anonymous_session_tokens_subject_idx
    ON honou.anonymous_session_tokens(subject_id);

-- Keep the FK, indexes and session tables intact during a compatibility rollback.
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='honou'
        AND table_name='co2_cart_history' AND column_name='a01_saved_anonymous_subject_id') THEN
        ALTER TABLE honou.co2_cart_history RENAME COLUMN a01_saved_anonymous_subject_id TO anonymous_subject_id;
        ALTER TABLE honou.co2_cart_history RENAME COLUMN a01_saved_idempotency_key TO idempotency_key;
        ALTER TABLE honou.co2_cart_history RENAME COLUMN a01_saved_request_fingerprint TO request_fingerprint;
    END IF;
END $$;

ALTER TABLE honou.co2_cart_history
    ADD COLUMN IF NOT EXISTS anonymous_subject_id UUID NULL,
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128) NULL,
    ADD COLUMN IF NOT EXISTS request_fingerprint CHAR(64) NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'co2_cart_history_anonymous_subject_fk'
          AND conrelid = 'honou.co2_cart_history'::regclass
    ) THEN
        ALTER TABLE honou.co2_cart_history
            ADD CONSTRAINT co2_cart_history_anonymous_subject_fk
            FOREIGN KEY (anonymous_subject_id)
            REFERENCES honou.anonymous_subjects(id)
            ON DELETE RESTRICT;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS co2_cart_history_subject_idempotency_uq
    ON honou.co2_cart_history(anonymous_subject_id, idempotency_key)
    WHERE anonymous_subject_id IS NOT NULL AND idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS co2_cart_history_anonymous_subject_created_idx
    ON honou.co2_cart_history(anonymous_subject_id, created_at DESC)
    WHERE anonymous_subject_id IS NOT NULL;

COMMIT;

BEGIN;
-- Keep the FK, indexes and session tables intact during a compatibility rollback.
DO $$
BEGIN
    IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='honou'
        AND table_name='co2_cart_history' AND column_name='anonymous_subject_id') THEN
        ALTER TABLE honou.co2_cart_history RENAME COLUMN anonymous_subject_id TO a01_saved_anonymous_subject_id;
        ALTER TABLE honou.co2_cart_history RENAME COLUMN idempotency_key TO a01_saved_idempotency_key;
        ALTER TABLE honou.co2_cart_history RENAME COLUMN request_fingerprint TO a01_saved_request_fingerprint;
    END IF;
END $$;

COMMIT;

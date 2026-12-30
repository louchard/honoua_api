-- PostgreSQL, isolated Tracking only. Execute the entire file as one unit.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
 IF current_database() <> 'honoua_tracking_mvp_postgres'
    OR to_regnamespace('tracking_039') IS NOT NULL THEN
   RAISE EXCEPTION '039: unexpected database or already installed';
 END IF;
 IF to_regnamespace('tracking_039_archive') IS NOT NULL THEN
   ALTER SCHEMA tracking_039_archive RENAME TO tracking_039;
 ELSE
   CREATE SCHEMA tracking_039;
   CREATE TABLE tracking_039.drafts (
     invitation_id uuid PRIMARY KEY REFERENCES public.tracking_invitation_033(invitation_id) ON DELETE CASCADE,
     revision uuid NOT NULL DEFAULT gen_random_uuid(),
     blocks jsonb NOT NULL CHECK (jsonb_typeof(blocks)='object')
   );
   CREATE TABLE tracking_039.details (
     account_id varchar(36) PRIMARY KEY REFERENCES public.tracking_professional_030(account_id),
     revision uuid NOT NULL DEFAULT gen_random_uuid(),
     private_fields jsonb NOT NULL CHECK (jsonb_typeof(private_fields)='object'),
     coordinates jsonb CHECK (jsonb_typeof(coordinates)='object')
   );
   CREATE TABLE tracking_039.selection (
     account_id varchar(36) REFERENCES tracking_039.details(account_id),
     product_id varchar(36) REFERENCES public.tracking_products(id),
     position smallint NOT NULL CHECK (position BETWEEN 0 AND 99),
     attributes jsonb NOT NULL CHECK (jsonb_typeof(attributes)='object'),
     PRIMARY KEY (account_id,product_id), UNIQUE(account_id,position)
   );
 END IF;
END $$;
REVOKE ALL ON SCHEMA tracking_039 FROM PUBLIC;
-- An invitation may also be consumed by 030 or revoked by the 035 CLI.
CREATE OR REPLACE FUNCTION tracking_039.close_draft() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
 DELETE FROM tracking_039.drafts WHERE invitation_id=NEW.invitation_id;
 RETURN NEW;
END $$;
CREATE TRIGGER close_draft_039 AFTER UPDATE OF consumed_at,revoked_at
 ON public.tracking_invitation_033 FOR EACH ROW
 WHEN (NEW.consumed_at IS NOT NULL OR NEW.revoked_at IS NOT NULL)
 EXECUTE FUNCTION tracking_039.close_draft();

-- Also invalidate stale edits/coordinates from the compatible phase4 routes.
CREATE OR REPLACE FUNCTION tracking_039.changed() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
 UPDATE tracking_039.details SET revision=gen_random_uuid(),
   coordinates=CASE WHEN OLD.locality IS DISTINCT FROM NEW.locality THEN NULL ELSE coordinates END
 WHERE account_id=NEW.account_id;
 RETURN NEW;
END $$;
CREATE TRIGGER changed_039 AFTER UPDATE ON public.tracking_professional_030
 FOR EACH ROW EXECUTE FUNCTION tracking_039.changed();
DELETE FROM tracking_039.drafts d USING public.tracking_invitation_033 i
 WHERE i.invitation_id=d.invitation_id AND (i.expires_at<=clock_timestamp()
 OR i.revoked_at IS NOT NULL OR i.consumed_at IS NOT NULL);
COMMIT;

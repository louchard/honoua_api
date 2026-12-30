-- Stop the isolated 039 application before switching back to 035.
BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
 IF current_database() <> 'honoua_tracking_mvp_postgres'
    OR to_regnamespace('tracking_039_archive') IS NOT NULL THEN
   RAISE EXCEPTION '039: unexpected database or archive already exists';
 END IF;
END $$;
DROP TRIGGER changed_039 ON public.tracking_professional_030;
DROP TRIGGER close_draft_039 ON public.tracking_invitation_033;
ALTER SCHEMA tracking_039 RENAME TO tracking_039_archive;
COMMIT;

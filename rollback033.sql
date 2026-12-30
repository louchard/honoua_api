-- Optional removal of an EMPTY registry only. Use invite033.py rollback for a live batch.
DO $$
BEGIN
 IF current_database() <> 'honoua_tracking_mvp_postgres' THEN
   RAISE EXCEPTION '035: wrong database';
 END IF;
 IF to_regclass('public.tracking_invitation_033') IS NOT NULL THEN
   LOCK TABLE public.tracking_invitation_033 IN ACCESS EXCLUSIVE MODE;
   IF EXISTS (SELECT 1 FROM public.tracking_invitation_033) THEN
     RAISE EXCEPTION '035: registry not empty';
   END IF;
   DROP TABLE public.tracking_invitation_033;
 END IF;
END $$;

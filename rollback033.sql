DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM tracking_invitation_033 WHERE consumed_at IS NOT NULL OR metadata <> '{}'::jsonb) THEN
  RAISE EXCEPTION 'rollback refused: invitation audit data is present'; END IF;
 DROP TABLE IF EXISTS tracking_invitation_033; END $$;
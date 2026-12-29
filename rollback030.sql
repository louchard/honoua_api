-- Only for an unused migration, after stopping the 030 writer.
BEGIN;
LOCK TABLE tracking_professional_030,tracking_categories_030 IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
 IF EXISTS (SELECT FROM tracking_professional_030) OR EXISTS (SELECT FROM tracking_categories_030) THEN
   RAISE EXCEPTION '030 contains data. Keep both tables.';
 END IF;
END $$;
DROP TABLE tracking_categories_030, tracking_professional_030;
COMMIT;

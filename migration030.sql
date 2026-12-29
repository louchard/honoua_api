BEGIN;
CREATE TABLE tracking_professional_030 (
 account_id varchar(36) PRIMARY KEY REFERENCES tracking_phase1_accounts(id),
 email varchar(254) UNIQUE NOT NULL,
 business_id varchar(64) UNIQUE NOT NULL,
 legal_name varchar(200) NOT NULL,
 activity varchar(200) NOT NULL,
 locality varchar(150) NOT NULL,
 specifics jsonb NOT NULL,
 publication jsonb,
 invitation_id uuid UNIQUE NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tracking_categories_030 (
 id varchar(36) PRIMARY KEY,
 owner_id varchar(36) NOT NULL REFERENCES tracking_phase1_accounts(id),
 name varchar(120) NOT NULL,
 UNIQUE(owner_id,name)
);
COMMIT;

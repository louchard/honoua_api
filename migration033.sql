-- TRACKING-PHASE4-BE-INVITATIONS-033
CREATE TABLE IF NOT EXISTS tracking_invitation_033 (
 invitation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 role text NOT NULL CHECK (role IN ('producteur','grossiste','transformateur','restaurateur','magasin')),
 token_hash text NOT NULL UNIQUE, issued_at timestamptz NOT NULL DEFAULT now(),
 expires_at timestamptz NOT NULL, revoked_at timestamptz NULL, consumed_at timestamptz NULL,
 metadata jsonb NOT NULL DEFAULT '{}'::jsonb, CHECK (expires_at > issued_at)
);
CREATE INDEX IF NOT EXISTS tracking_invitation_033_active_idx ON tracking_invitation_033(role,expires_at) WHERE revoked_at IS NULL AND consumed_at IS NULL;
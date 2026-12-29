"""Private operator CLI for TRACKING-PHASE4-BE-INVITATIONS-033."""
from __future__ import annotations
import argparse,hashlib,os,secrets,sys
from datetime import datetime,timedelta,timezone
import psycopg2
ROLES=("producteur","grossiste","transformateur","restaurateur","magasin"); TTL=timedelta(hours=24)
def _db():
 dsn=os.environ.get("TRACKING_DATABASE_URL")
 if not dsn: raise SystemExit("TRACKING_DATABASE_URL manquante")
 return psycopg2.connect(dsn,sslmode=os.environ.get("TRACKING_SSLMODE","verify-full"))
def _hash(token):
 pepper=os.environ.get("TRACKING_INVITATION_PEPPER")
 if not pepper: raise SystemExit("TRACKING_INVITATION_PEPPER manquante")
 return hashlib.sha256((pepper+token).encode()).hexdigest()
def issue_all():
 if not sys.stdout.isatty() or not sys.stdin.isatty(): raise SystemExit("sortie interactive obligatoire")
 conn=_db(); now=datetime.now(timezone.utc); rows=[]
 try:
  with conn:
   with conn.cursor() as cur:
    for role in ROLES:
     token=secrets.token_urlsafe(32)
     cur.execute("INSERT INTO tracking_invitation_033(role,token_hash,issued_at,expires_at,metadata) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING invitation_id,expires_at",(role,_hash(token),now,now+TTL,"{}"))
     row=cur.fetchone()
     if not row: raise RuntimeError("invitation non créée")
     rows.append((str(row[0]),role,row[1].isoformat(),token))
  print("TRANSMISSION PRIVEE REQUISE")
  for iid,role,expiry,token in rows: print(f"{iid}|{role}|{expiry}|{token}")
 finally: conn.close()
def revoke(invitation_id):
 conn=_db()
 try:
  with conn:
   with conn.cursor() as cur:
    cur.execute("UPDATE tracking_invitation_033 SET revoked_at=now() WHERE invitation_id=%s AND revoked_at IS NULL AND consumed_at IS NULL RETURNING invitation_id",(invitation_id,))
    if not cur.fetchone(): raise SystemExit("invitation absente, expirée ou déjà consommée")
 finally: conn.close()
if __name__=="__main__":
 p=argparse.ArgumentParser(); p.add_argument("command",choices=("issue-all","revoke")); p.add_argument("invitation_id",nargs="?"); a=p.parse_args()
 if a.command=="issue-all": issue_all()
 elif a.invitation_id: revoke(a.invitation_id)
 else: p.error("invitation_id requis")
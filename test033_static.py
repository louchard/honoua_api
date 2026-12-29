from pathlib import Path
src=Path("invite033.py").read_text()
assert all(x in src for x in ("TRACKING_INVITATION_PEPPER","ON CONFLICT DO NOTHING","sys.stdout.isatty","expires_at","revoked_at"))
assert "password" not in src.lower()
print("033 static checks: PASS")
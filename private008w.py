"""Local private workstation only. Export directly to an encrypted vault file."""
import getpass
import json
import sys
import warnings
import os
from tracking008w import box, passwords, check, ROLES
from cryptography.fernet import Fernet

def export(request,key,token,vault_key):
    ids=json.loads(box(key,request,"ids").decrypt(token.encode()))
    check(set(ids)==set(ROLES))
    pw=passwords(key,request)
    return Fernet(vault_key).encrypt(json.dumps({r:[ids[r],pw[r]] for r in ROLES}).encode())

if __name__=="__main__":
    try:
        check(sys.stdin.isatty() and sys.stderr.isatty())
        warnings.simplefilter("error",getpass.GetPassWarning)
        ask=getpass.getpass
        mode=sys.argv[1]
        vault=ask("Clé locale du coffre (64 hex) : ")
        import base64
        vk=base64.urlsafe_b64encode(bytes.fromhex(vault))
        if mode=="save":
            blob=export(ask("REQUEST : "),ask("KEY : "),ask("Bordereau chiffré : "),vk)
            with os.fdopen(os.open("008W.private",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
                f.write(blob)
        elif mode=="read":
            check(sys.stdout.isatty())
            with open("008W.private","rb") as f:
                items=json.loads(Fernet(vk).decrypt(f.read()))
            role=input("Rôle : ")
            check(role in ROLES)
            print(*items[role],sep="\n")
        else:
            raise ValueError()
    except Exception:
        sys.exit("Opération refusée")

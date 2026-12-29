"""Private operator only. Deliver the token via a secure single-recipient channel."""

import sys
import getpass
import warnings
from app.routers.tracking_professional import issue

if __name__ == "__main__":
    try:
        if not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr)):
            raise ValueError()
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = issue(
            input("Rôle : "),
            getpass.getpass("Adresse pro : "),
            getpass.getpass("Identifiant établissement : "),
        )
        print(token)
    except Exception:
        sys.exit("Invitation refusée")

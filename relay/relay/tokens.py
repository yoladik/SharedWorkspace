"""Vygeneruje hodnotu proměnné MEMBERS s náhodným tokenem pro každého člena.

    python -m relay.tokens ladislav:ui kamarad:core
"""

from __future__ import annotations

import secrets
import sys


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit("Použití: python -m relay.tokens jméno:role [jméno2:role2 ...]")
    items = []
    for a in argv:
        name, _, role = a.partition(":")
        if not name or not role:
            sys.exit(f"Neplatný argument {a!r}, čekám jméno:role")
        token = secrets.token_urlsafe(24)
        items.append(f"{name}:{role}:{token}")
        print(f"{name} ({role}) – jeho token pro sw-init: {token}")
    print("\nNa Railway nastav proměnnou:\nMEMBERS=" + ",".join(items))


if __name__ == "__main__":
    main(sys.argv[1:])

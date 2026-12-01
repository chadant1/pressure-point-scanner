"""Who is using the app - the SEC requires every automated client to identify itself.

The name and email are stored only in this computer account's settings folder,
so a copy of the app given to someone else never carries them.
"""
from __future__ import annotations

import json
import re
import unicodedata

from .config import APP_DIR

IDENTITY_FILE = APP_DIR / "identity.json"
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net", "test.com", "email.com", "domain.com"}
PLACEHOLDER_NAMES = {"jane doe", "john doe", "test", "name", "your name", "first last", "asdf"}


def identity_problem(name: str, email: str) -> str:
    """Why a name/email is not acceptable to send to the SEC, or "" if it is fine."""
    name = " ".join((name or "").split())
    email = (email or "").strip()
    if not name:
        return "Enter your name."
    if "@" in name or len(name) < 2 or not any(ch.isalpha() for ch in name):
        return "Enter your real name (first and last name)."
    if name.lower() in PLACEHOLDER_NAMES:
        return "Enter your own name, not an example name."
    if not email:
        return "Enter your email address."
    if not EMAIL_RE.match(email):
        return "That email address doesn't look right. Example: jsmith@gmail.com"
    if email.split("@", 1)[1].lower() in PLACEHOLDER_DOMAINS:
        return "Enter your own email address, not an example address."
    return ""


def load_identity() -> tuple[str, str]:
    try:
        d = json.loads(IDENTITY_FILE.read_text(encoding="utf-8"))
        return str(d.get("name", "")), str(d.get("email", ""))
    except Exception:
        return "", ""


def save_identity(name: str, email: str) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    IDENTITY_FILE.write_text(json.dumps({"name": " ".join(name.split()), "email": email.strip()}, indent=2),
                             encoding="utf-8")


def has_identity() -> bool:
    return identity_problem(*load_identity()) == ""


def sec_user_agent() -> str | None:
    """'Name email' for the SEC User-Agent header, or None if no valid identity is saved."""
    name, email = load_identity()
    if identity_problem(name, email):
        return None
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    ascii_name = " ".join(re.sub(r"[^A-Za-z0-9 .,'-]", " ", ascii_name).split()) or "PressurePointScanner user"
    return f"{ascii_name} {email.strip()}"

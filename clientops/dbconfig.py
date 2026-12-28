import os
from pathlib import Path
from secrets import token_urlsafe

from dotenv import dotenv_values
from sqlalchemy import URL, create_engine

ENV = Path(__file__).resolve().parents[1] / ".env"
TENANTS = ("north", "south")


def setting(key, default=None):
    value = os.getenv(key) or dotenv_values(ENV).get(key) or default
    if not value:
        raise RuntimeError(f"Missing {key}. Run python -m clientops.dbconfig")
    return value


def credential(key):
    """Resolve mounted secrets at use time. A missing mount must not fall back."""
    path = os.getenv(key + "_FILE")
    if path is None:
        return setting(key)
    try:
        value = Path(path).read_text(encoding="utf8").rstrip("\r\n")
    except (OSError, UnicodeError):
        raise RuntimeError(f"Cannot load credential for {key}") from None
    if not value:
        raise RuntimeError(f"Empty credential for {key}")
    return value


def password(user):
    return credential(
        "POSTGRES_PASSWORD" if user == "owner" else f"CLIENTOPS_{user.upper()}_PASSWORD"
    )


def engine(user):
    if user not in (*TENANTS, "owner", "workspace"):
        raise ValueError("Invalid database identity")
    url = URL.create(
        "postgresql+psycopg",
        username=f"clientops_{user}",
        password=password(user),
        host=os.getenv("CLIENTOPS_DB_HOST", "127.0.0.1"),
        port=int(setting("CLIENTOPS_DB_PORT", "15432")),
        database="clientops",
    )
    return create_engine(
        url, pool_pre_ping=True, hide_parameters=True, connect_args={"connect_timeout": 5}
    )


if __name__ == "__main__":
    existing = dotenv_values(ENV)
    with open(
        ENV, "a", encoding="utf8", opener=lambda path, flags: os.open(path, flags, 0o600)
    ) as stream:
        for key in (
            "CLIENTOPS_INTEGRATION_KEY",
            "POSTGRES_PASSWORD",
            "CLIENTOPS_NORTH_PASSWORD",
            "CLIENTOPS_SOUTH_PASSWORD",
            "CLIENTOPS_WORKSPACE_PASSWORD",
            "TEMPORAL_DB_PASSWORD",
            "KC_ADMIN_PASSWORD",
            "KC_DB_PASSWORD",
            "KC_NORTH_INVESTIGATOR",
            "KC_NORTH_SUPPORT",
            "KC_NORTH_AUDITOR",
            "KC_SOUTH_INVESTIGATOR",
            "KC_NORTH_ADMIN",
            "KC_NORTH_REVIEWER",
            "KC_NORTH_APPROVER",
            "COMMERCE_PG_OWNER",
            "COMMERCE_PG_PASSWORD",
            "COMMERCE_WORKSPACE_KEY",
            "COMMERCE_NORTH_KEY",
            "COMMERCE_SOUTH_KEY",
            "COMMERCE_GRAFANA_PASSWORD",
            "CLIENTOPS_VIEWER_PASSWORD",
        ):
            if key not in existing:
                print(f"\n{key}={token_urlsafe(32)}", file=stream)

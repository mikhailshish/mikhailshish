"""Generate local Compose credentials and prepare private worker directories."""

import base64
import hashlib
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    for directory in ("config", "plugins", "logs", "data/bam", "data/reference"):
        (ROOT / directory).mkdir(parents=True, exist_ok=True)

    runtime = ROOT / ".runtime"
    (runtime / "sockets").mkdir(parents=True, exist_ok=True, mode=0o700)
    (runtime / "sockets").chmod(0o700)
    for service in ("postgres", "redis"):
        socket_dir = runtime / "sockets" / service
        socket_dir.mkdir(exist_ok=True)
        socket_dir.chmod(0o777)
    for directory in ("results", "images"):
        (runtime / directory).mkdir(exist_ok=True)

    env = ROOT / ".env"
    if env.exists():
        print("Using existing .env and its credentials.")
        return

    values = dict(line.split("=", 1) for line in (ROOT / ".env.example").read_text().splitlines())
    for name in (
        "AIRFLOW_DB_PASSWORD",
        "AIRFLOW__API_AUTH__JWT_SECRET",
        "AIRFLOW__API__SECRET_KEY",
        "_AIRFLOW_WWW_USER_PASSWORD",
        "REGISTRY_DB_PASSWORD",
        "REGISTRY_SECRET_KEY",
        "REGISTRY_CNV_IMPORT_TOKEN",
    ):
        values[name] = secrets.token_urlsafe(48)
    values["AIRFLOW_UID"] = str(os.getuid())
    values["FERNET_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    values["REGISTRY_CNV_IMPORT_TOKEN_SHA256"] = hashlib.sha256(
        values["REGISTRY_CNV_IMPORT_TOKEN"].encode("ascii")
    ).hexdigest()
    fd = os.open(env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as destination:
        destination.writelines(f"{name}={value}\n" for name, value in values.items())
    print("Created private .env. Keep its credentials local.")


if __name__ == "__main__":
    main()

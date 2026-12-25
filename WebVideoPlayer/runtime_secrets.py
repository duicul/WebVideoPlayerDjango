import json
import os
import secrets
from pathlib import Path


SECRET_FILE = Path(__file__).resolve().parent / ".runtime-secrets.json"
CSRF_ORIGINS_FILE = Path(__file__).resolve().parent / ".csrf-trusted-origins"
CSRF_ORIGINS_TEMPLATE = (
    "# Add one complete HTTPS origin per line.\n"
    "# Example: https://example-host.example:7700\n"
)


def _generate_secrets():
    return {
        "django_secret_key": secrets.token_urlsafe(50),
        "internal_service_token": secrets.token_urlsafe(32),
    }


def load_or_create_runtime_secrets():
    try:
        fd = os.open(
            str(SECRET_FILE),
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError:
        pass
    else:
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as secret_file:
                json.dump(_generate_secrets(), secret_file)
        except Exception:
            SECRET_FILE.unlink(missing_ok=True)
            raise

    try:
        with SECRET_FILE.open("r", encoding="utf-8") as secret_file:
            values = json.load(secret_file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            "Unable to read runtime secrets from %s" % SECRET_FILE
        ) from error

    if not isinstance(values, dict):
        raise RuntimeError("Runtime secrets file must contain a JSON object")

    for key in ("django_secret_key", "internal_service_token"):
        if not isinstance(values.get(key), str) or not values[key]:
            raise RuntimeError("Runtime secrets file is missing %s" % key)

    try:
        os.chmod(SECRET_FILE, 0o600)
    except OSError as error:
        raise RuntimeError(
            "Unable to secure runtime secrets file %s" % SECRET_FILE
        ) from error
    return values


def ensure_csrf_origins_file():
    try:
        fd = os.open(
            str(CSRF_ORIGINS_FILE),
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    except FileExistsError:
        pass
    else:
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as origins_file:
                origins_file.write(CSRF_ORIGINS_TEMPLATE)
        except Exception:
            CSRF_ORIGINS_FILE.unlink(missing_ok=True)
            raise

    try:
        os.chmod(CSRF_ORIGINS_FILE, 0o600)
    except OSError as error:
        raise RuntimeError(
            "Unable to secure trusted origins file %s" % CSRF_ORIGINS_FILE
        ) from error

    return CSRF_ORIGINS_FILE

"""Telegram Mini App authentication: validation of the ``initData`` signature.

Algorithm (https://core.telegram.org/bots/webapps, "Validating data received via the Mini App"):

    secret_key       = HMAC_SHA256(key="WebAppData", msg=bot_token)
    data_check_string = all fields except ``hash``, sorted by key, "key=value" joined by "\n"
    valid            = hex(HMAC_SHA256(key=secret_key, msg=data_check_string)) == hash

The user id is taken only from validated data, never from anything else the
client sends, so one user cannot act as another. ``auth_date`` must be recent:
a leaked initData string stops working after ``max_age`` seconds.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class InitDataError(Exception):
    """initData is missing, malformed, forged or expired."""


@dataclass(frozen=True)
class WebAppUser:
    id: int
    first_name: str
    language_code: str | None
    auth_date: int


def secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def sign(fields: dict[str, str], bot_token: str) -> str:
    """Hash for the given fields (used by tests and the local dev helper)."""
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()) if k != "hash")
    return hmac.new(secret_key(bot_token), check.encode(), hashlib.sha256).hexdigest()


def validate(init_data: str, bot_token: str, max_age: int, now: float | None = None) -> WebAppUser:
    if not init_data or len(init_data) > 8192 or not bot_token:
        raise InitDataError("missing")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as e:
        raise InitDataError("malformed") from e
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise InitDataError("duplicate keys")
    received = fields.get("hash", "")
    if not hmac.compare_digest(sign(fields, bot_token), received):
        raise InitDataError("bad signature")
    try:
        auth_date = int(fields["auth_date"])
        user = json.loads(fields["user"])
        uid = int(user["id"])
    except (KeyError, ValueError, TypeError) as e:
        raise InitDataError("no user") from e
    now = time.time() if now is None else now
    if auth_date > now + 60 or now - auth_date > max_age:
        raise InitDataError("expired")
    if uid <= 0 or user.get("is_bot"):
        raise InitDataError("bad user")
    return WebAppUser(
        id=uid,
        first_name=str(user.get("first_name", ""))[:64],
        language_code=user.get("language_code"),
        auth_date=auth_date,
    )

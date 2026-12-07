"""Mini App API + static frontend: ``python -m smartday.api``."""

from __future__ import annotations

import uvicorn

from smartday.api.app import create_app
from smartday.config import get_settings
from smartday.logging_setup import setup_logging


def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set: it is needed to verify Mini App signatures.")
    # access_log off: URLs may contain dates/ids; errors are still logged
    uvicorn.run(create_app(settings), host=settings.api_host, port=settings.api_port, access_log=False,
                proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()

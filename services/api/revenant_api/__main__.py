"""``python -m revenant_api``: serve on BIND_HOST (default 127.0.0.1), API_PORT (default 8000)."""

import uvicorn

from .main import app
from .settings import load_settings


def main() -> None:
    s = load_settings()
    uvicorn.run(app, host=s.bind_host, port=s.api_port)


if __name__ == "__main__":
    main()

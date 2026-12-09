"""ASGI entry point: uvicorn app.asgi:app

The application object is built here, not in app.main, so importing the
factory module stays side-effect free (tests build their own app).
"""

from __future__ import annotations

from app.main import create_app

app = create_app()

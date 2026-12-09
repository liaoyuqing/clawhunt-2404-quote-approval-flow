"""FastAPI application factory.

Injectables (clock, notifier, IAM directory) are constructor arguments so tests
can swap them without monkeypatching module globals.
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.sales_approvals import router as sales_router
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.errors import install_error_handlers
from app.core.iam import HttpIamDirectory, IamDirectory, InMemoryDirectory
from app.core.notify import HttpNotifier, InMemoryNotifier, Notifier

DESCRIPTION = (
    "Quote approval workflow: submit, approve, reject, withdraw and the "
    "24h/48h timeout reminder scan for the sales workbench."
)


def create_app(
    settings: Settings | None = None,
    clock: Clock | None = None,
    notifier: Notifier | None = None,
    iam: IamDirectory | None = None,
) -> FastAPI:
    settings = settings or Settings.load()

    app = FastAPI(
        title="Sales Quote Approval API",
        version="1.0.0",
        description=DESCRIPTION,
        openapi_tags=[{"name": "sales-approvals", "description": "Quote approval flow"}],
    )
    app.state.settings = settings
    app.state.clock = clock or SystemClock()
    if notifier is not None:
        app.state.notifier = notifier
    elif settings.notify_base_url:
        app.state.notifier = HttpNotifier(settings.notify_base_url)
    else:
        app.state.notifier = InMemoryNotifier()
    if iam is not None:
        app.state.iam = iam
    elif settings.app_env == "prod":
        app.state.iam = HttpIamDirectory()
    else:
        # Empty directory: resolving a role fails loudly with
        # APPROVER_NOT_CONFIGURED instead of silently approving something.
        app.state.iam = InMemoryDirectory()

    install_error_handlers(app)
    app.include_router(sales_router)

    @app.get("/healthz", tags=["ops"], summary="Liveness probe")
    def healthz() -> dict:
        return {"status": "ok", "version": app.version}

    return app


# ASGI entry point for uvicorn lives in app/asgi.py so that importing this
# module never touches the environment.

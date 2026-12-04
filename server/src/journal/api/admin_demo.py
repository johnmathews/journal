"""``POST /api/admin/demo/run-now``: queue a demo account's maintenance cycle.

The cycle itself (restore, publish the due diary entries, snapshot; see
``services/demo/maintenance.py``) runs on the server's own maintenance thread,
never in the caller's process, so storyline work stays single-writer. This
route only queues it and returns 202. ``journal demo run-now`` calls it.

Admin only. A demo account never reaches it: ``/api/admin`` is on the demo
deny list (``demo_policy``).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from starlette.responses import JSONResponse

from journal.api._handler import handler
from journal.auth import get_authenticated_user

if TYPE_CHECKING:
    from collections.abc import Callable

    from mcp.server.mcpserver import MCPServer
    from starlette.requests import Request

    from journal.service_registry import ServicesDict

log = logging.getLogger(__name__)


def register_admin_demo_routes(
    mcp: MCPServer,
    services_getter: Callable[[], ServicesDict | None],
) -> None:
    @mcp.custom_route(
        "/api/admin/demo/run-now",
        methods=["POST"],
        name="api_admin_demo_run_now",
    )
    @handler(services_getter, parse_json=True)
    def admin_demo_run_now(
        request: Request, services: ServicesDict, body: dict[str, Any]
    ) -> JSONResponse:
        """Queue one maintenance cycle for a demo account. Body: ``{user_id}``."""
        admin = get_authenticated_user(request)
        if not admin.is_admin:
            return JSONResponse(
                {"error": "forbidden", "message": "Admin access required"},
                status_code=403,
            )
        user_id = body.get("user_id")
        if not isinstance(user_id, int) or isinstance(user_id, bool):
            return JSONResponse(
                {"error": "bad_request", "message": "Send the account's user_id as a number."},
                status_code=400,
            )
        maintenance = services.get("demo_maintenance")
        if maintenance is None or not maintenance.is_running():
            return JSONResponse(
                {
                    "error": "demo_feed_off",
                    "message": (
                        "Demo maintenance is not running. "
                        "Set DEMO_FEED_ENABLED=true and restart the server."
                    ),
                },
                status_code=503,
            )
        target = services["user_repo"].get_user_by_id(user_id)
        if target is None or not target.is_demo:
            return JSONResponse(
                {
                    "error": "not_a_demo_account",
                    "message": f"User {user_id} is not a demo account.",
                },
                status_code=404,
            )
        if not maintenance.request_run(user_id):
            return JSONResponse(
                {
                    "error": "demo_cycle_pending",
                    "message": f"A cycle for user {user_id} is already queued or running.",
                },
                status_code=409,
            )
        log.info("Admin user %d queued a demo cycle for user %d", admin.user_id, user_id)
        return JSONResponse({"user_id": user_id, "queued": True}, status_code=202)

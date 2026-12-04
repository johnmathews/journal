"""Each account's context files: the lists that prime OCR and transcription.

- ``GET    /api/users/me/context-files`` — the caller's files, by name, and the caps.
- ``PUT    /api/users/me/context-files/{name}`` — create or replace one file,
  body ``{"content": "<markdown>"}``.
- ``DELETE /api/users/me/context-files/{name}`` — remove one file.

Every route is scoped to the signed-in user; there is no way to name another
account's files. A demo account may read its files but not change them
(``journal.demo_policy``). Caps and name rules: ``journal.db.context_file_repository``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from starlette.responses import JSONResponse

from journal.api._handler import JsonBody, handler
from journal.auth import get_authenticated_user
from journal.db.context_file_repository import (
    MAX_ACCOUNT_BYTES,
    MAX_FILE_BYTES,
    ContextFile,
    ContextFileError,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from mcp.server.mcpserver import MCPServer
    from starlette.requests import Request

    from journal.service_registry import ServicesDict

log = logging.getLogger(__name__)


def _file_body(f: ContextFile) -> dict[str, object]:
    return {
        "name": f.name,
        "content": f.content,
        "updated_at": f.updated_at,
        "size_bytes": len(f.content.encode("utf-8")),
    }


def register_context_files_routes(
    mcp: MCPServer,
    services_getter: Callable[[], ServicesDict | None],
) -> None:
    """Register the /api/users/me/context-files routes."""

    @mcp.custom_route(
        "/api/users/me/context-files", methods=["GET"], name="api_context_files_list",
    )
    @handler(services_getter)
    def list_context_files(
        request: Request, services: ServicesDict, body: None,
    ) -> JSONResponse:
        user = get_authenticated_user(request)
        files = services["context_file_repo"].list_files(user.user_id)
        return JSONResponse({
            "files": [_file_body(f) for f in files],
            "max_file_bytes": MAX_FILE_BYTES,
            "max_account_bytes": MAX_ACCOUNT_BYTES,
        })

    @mcp.custom_route(
        "/api/users/me/context-files/{name}", methods=["PUT"], name="api_context_file_put",
    )
    @handler(services_getter, parse_json=JsonBody())
    def put_context_file(
        request: Request, services: ServicesDict, body: dict,
    ) -> JSONResponse:
        user = get_authenticated_user(request)
        name = request.path_params["name"]
        content = body.get("content")
        if not isinstance(content, str):
            return JSONResponse(
                {"error": "invalid_field", "message": "content must be a string"},
                status_code=400,
            )
        try:
            saved = services["context_file_repo"].put_file(user.user_id, name, content)
        except ContextFileError as e:
            return JSONResponse({"error": e.code, "message": str(e)}, status_code=400)
        log.info("Context file %r saved for user %d", name, user.user_id)
        return JSONResponse(_file_body(saved))

    @mcp.custom_route(
        "/api/users/me/context-files/{name}",
        methods=["DELETE"],
        name="api_context_file_delete",
    )
    @handler(services_getter)
    def delete_context_file(
        request: Request, services: ServicesDict, body: None,
    ) -> JSONResponse:
        user = get_authenticated_user(request)
        name = request.path_params["name"]
        if not services["context_file_repo"].delete_file(user.user_id, name):
            return JSONResponse(
                {"error": "not_found", "message": f"No context file named {name!r}"},
                status_code=404,
            )
        log.info("Context file %r deleted for user %d", name, user.user_id)
        return JSONResponse({"deleted": True})

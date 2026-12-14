"""MCP servers resource — register your own REST endpoints as custom agent tools.

Each server exposes one or more typed REST endpoints (``tool_defs``) that the agent calls
by name. Egress happens server-side, IP-pinned, with your secret injected and never shown
to the agent. Attach a server to an agent by passing its ``slug`` in ``tools=[...]``:

    srv = client.mcp_servers.create(
        name="acme billing", url="https://api.acme.com/v1",
        auth_type="bearer", secret="sk-...",
        tool_defs=[{"name": "get_invoice", "method": "GET", "path": "/invoices/{id}"}],
    )
    client.agents.create(name="ops", tools=[srv.slug])

A hosted MCP server that needs an OAuth sign-in takes ``auth_type="oauth2"`` and no secret.
The owner signs in once; tokens are stored and refreshed server-side:

    srv = client.mcp_servers.create(
        name="beehiiv", url="https://mcp.beehiiv.com/mcp", kind="mcp_http", auth_type="oauth2",
    )
    link = client.mcp_servers.start_oauth(srv.id)  # send the owner to link.authorization_url
"""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Any, Literal

from .._http import seg
from .._types import AppExternalOAuthInitiation, McpServer

if TYPE_CHECKING:
    from .._http import HTTPClient

# Sentinel so update() can distinguish "omit" from "explicitly set to None" (e.g. clear secret).
_UNSET: Any = object()


class McpServers:
    """client.mcp_servers — CRUD for user-defined custom tool servers."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def create(
        self,
        *,
        name: str,
        url: str,
        tool_defs: builtins.list[dict[str, Any]] | None = None,
        kind: str = "rest_api",
        auth_type: str = "none",
        auth_config: dict[str, Any] | None = None,
        secret: str | None = None,
        secrets: dict[str, str] | None = None,
        description: str | None = None,
        user_id: str | None = None,
        auto_approve: bool = False,
        script_source: str | None = None,
        script_allowlist: builtins.list[str] | None = None,
    ) -> McpServer:
        """Register a custom tool server. ``kind`` is rest_api (default), mcp_http,
        mcp_sse, or script. ``auth_type`` is one of none/bearer/custom_header/
        api_key_in_url/oauth_token/oauth2/multi_key/token_exchange; ``secret`` is write-only.
        ``multi_key`` and ``token_exchange`` take their named keys in ``secrets`` instead
        (``{"client_id": "...", "api_key": "..."}``). ``kind=script`` takes
        ``script_source`` and rejects ``user_id``."""
        body: dict[str, Any] = {
            "name": name,
            "url": url,
            "kind": kind,
            "auth_type": auth_type,
            "auth_config": auth_config or {},
            "auto_approve": auto_approve,
        }
        if tool_defs is not None:
            body["tool_defs"] = tool_defs
        if secret is not None:
            body["secret"] = secret
        if secrets is not None:
            body["secrets"] = secrets
        if description is not None:
            body["description"] = description
        if user_id is not None:
            body["user_id"] = user_id
        if script_source is not None:
            body["script_source"] = script_source
        if script_allowlist is not None:
            body["script_allowlist"] = script_allowlist
        resp = self._http.request("POST", "/mcp-servers", json=body)
        return McpServer.from_dict(resp.json())

    def list(self, *, user_id: str | None = None) -> builtins.list[McpServer]:
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request("GET", "/mcp-servers", params=params)
        return [McpServer.from_dict(d) for d in resp.json()["data"]]

    def get(self, server_id: int, *, user_id: str | None = None) -> McpServer:
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request("GET", f"/mcp-servers/{seg(server_id)}", params=params)
        return McpServer.from_dict(resp.json())

    def update(
        self,
        server_id: int,
        *,
        name: str | None = None,
        url: str | None = None,
        auth_type: str | None = None,
        auth_config: dict[str, Any] | None = None,
        secret: Any = _UNSET,
        secrets: dict[str, str] | None = None,
        tool_defs: builtins.list[dict[str, Any]] | None = None,
        description: str | None = None,
        status: str | None = None,
        auto_approve: bool | None = None,
        visibility: Literal["personal", "organization"] | None = None,
        user_id: str | None = None,
        script_source: str | None = None,
        script_allowlist: builtins.list[str] | None = None,
    ) -> McpServer:
        """Patch a custom tool. ``visibility="organization"`` lets members of your organization
        who run a Mate you shared use this tool; ``"personal"`` (the default) takes it back.
        Only the person who owns the tool can change it."""
        body: dict[str, Any] = {}
        if auto_approve is not None:
            body["auto_approve"] = auto_approve
        if visibility is not None:
            body["visibility"] = visibility
        if name is not None:
            body["name"] = name
        if url is not None:
            body["url"] = url
        if auth_type is not None:
            body["auth_type"] = auth_type
        if auth_config is not None:
            body["auth_config"] = auth_config
        if secret is not _UNSET:
            body["secret"] = secret  # None clears the stored secret
        if secrets is not None:
            body["secrets"] = secrets  # merged by name; {} clears every named key
        if tool_defs is not None:
            body["tool_defs"] = tool_defs
        if description is not None:
            body["description"] = description
        if status is not None:
            body["status"] = status
        if script_source is not None:
            body["script_source"] = script_source
        if script_allowlist is not None:
            body["script_allowlist"] = script_allowlist
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request(
            "PATCH", f"/mcp-servers/{seg(server_id)}", json=body, params=params
        )
        return McpServer.from_dict(resp.json())

    def approve(self, server_id: int, *, user_id: str | None = None) -> McpServer:
        """Trust this server so write/script tools run unattended (sets ``auto_approve``).

        Prefer ``auto_approve=True`` on create. After a script identity change,
        call this once you have reviewed the new source.
        """
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request("POST", f"/mcp-servers/{seg(server_id)}/approve", params=params)
        return McpServer.from_dict(resp.json())

    def start_oauth(
        self, server_id: int, *, user_id: str | None = None
    ) -> AppExternalOAuthInitiation:
        """Start the owner's sign-in to an ``auth_type="oauth2"`` MCP server.

        Discovers the server's authorization server and registers a client on first use.
        Send the owner to ``authorization_url``; they return to the m8tes Apps page, which
        completes the sign-in.
        """
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request(
            "POST", f"/mcp-servers/{seg(server_id)}/oauth/start", params=params
        )
        return AppExternalOAuthInitiation.from_dict(resp.json())

    def complete_oauth(
        self, server_id: int, *, code: str, state: str, user_id: str | None = None
    ) -> McpServer:
        """Finish sign-in with the ``code`` and ``state`` from the redirect. Discovers tools."""
        params = {"user_id": user_id} if user_id else None
        resp = self._http.request(
            "POST",
            f"/mcp-servers/{seg(server_id)}/oauth/complete",
            json={"code": code, "state": state},
            params=params,
        )
        return McpServer.from_dict(resp.json())

    def delete(self, server_id: int, *, user_id: str | None = None) -> None:
        params = {"user_id": user_id} if user_id else None
        self._http.request("DELETE", f"/mcp-servers/{seg(server_id)}", params=params)

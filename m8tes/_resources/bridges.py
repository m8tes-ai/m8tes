"""Bridges resource — the account's iMessage lines.

A bridge is a dedicated iMessage number, run by Blooio. Connect one with ``provision_blooio``
and bind an agent to it via ``agents.create/update(bridge_id=...)``.

iMessage is in private beta: ``provision_blooio`` and ``update`` with ``status="active"`` raise
HTTP 403 ``feature_disabled`` until it opens. Reading, renaming, disabling and deleting an
existing bridge always work.
"""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING

from .._http import seg
from .._types import Bridge

if TYPE_CHECKING:
    from .._http import HTTPClient


class Bridges:
    """client.bridges — manage the account's dedicated iMessage numbers."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def provision_blooio(
        self, number: str, *, api_key: str | None = None, user_id: str | None = None
    ) -> Bridge:
        """Connect a managed Blooio iMessage number (a dedicated line) to your account.

        ``number`` is the dedicated Blooio number in E.164 (e.g. ``"+15551234567"``). Pass
        ``api_key`` to bring your own Blooio account (stored encrypted). Without it the
        number comes from the m8tes Blooio account, which only m8tes operators may set up
        (HTTP 403 ``operator_only`` otherwise; email sales@m8tes.ai). Pass ``user_id`` to
        bind the line to a specific end-user for multi-tenant isolation. Registers the
        inbound webhook with Blooio and returns the bridge, whose ``provider_number`` is the
        connected number. Raises if Blooio isn't configured (HTTP 503)
        or the number is invalid / already claimed / not on the account (HTTP 400).

        iMessage is in private beta. While it is off for your account, this raises with HTTP
        403 and code ``feature_disabled``; retrying will not help."""
        body: dict = {"number": number}
        if api_key is not None:
            body["api_key"] = api_key
        if user_id is not None:
            body["user_id"] = user_id
        resp = self._http.request("POST", "/bridges/provision-blooio", json=body)
        return Bridge.from_dict(resp.json())

    def list(self) -> builtins.list[Bridge]:
        resp = self._http.request("GET", "/bridges")
        return [Bridge.from_dict(d) for d in resp.json()["data"]]

    def get(self, bridge_id: int) -> Bridge:
        resp = self._http.request("GET", f"/bridges/{seg(bridge_id)}")
        return Bridge.from_dict(resp.json())

    def update(
        self, bridge_id: int, *, name: str | None = None, status: str | None = None
    ) -> Bridge:
        """Rename a bridge, or switch it off (``status="disabled"``) or on (``"active"``).

        While iMessage is in private beta and off, ``status="active"`` on a disabled bridge
        raises HTTP 403 ``feature_disabled``. A bridge of a removed connection type (``kind``
        other than ``"blooio"``) cannot be switched back on (HTTP 400).
        """
        body: dict = {}
        if name is not None:
            body["name"] = name
        if status is not None:
            body["status"] = status
        resp = self._http.request("PATCH", f"/bridges/{seg(bridge_id)}", json=body)
        return Bridge.from_dict(resp.json())

    def test(self, bridge_id: int) -> dict:
        """Check that Blooio is reachable and accepts the bridge's key.

        No message is sent. Returns ``{"ok": bool, "detail": str|None}``
        — use it to debug a bridge that isn't receiving or sending messages."""
        resp = self._http.request("POST", f"/bridges/{seg(bridge_id)}/test")
        result: dict = resp.json()
        return result

    def delete(self, bridge_id: int) -> None:
        """Delete a bridge. Fails (409) if agents are still bound to it."""
        self._http.request("DELETE", f"/bridges/{seg(bridge_id)}")

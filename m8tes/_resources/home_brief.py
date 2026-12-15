"""Home Brief resource: the generated overview strip on the home page."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .._types import HomeBriefState, HomeBriefVersion, SyncPage
from ._utils import _build_params

if TYPE_CHECKING:
    from .._http import HTTPClient


class HomeBrief:
    """client.home_brief: a headline and up to six tiles for the company, each team and each
    mate, saved as versions.

    A write that fails validation raises ``ValidationError`` (HTTP 422) with the reasons and
    changes nothing: the previous version stays the Brief.
    """

    def __init__(self, http: HTTPClient):
        self._http = http

    def get(self, *, user_id: str | None = None) -> HomeBriefState:
        """The newest version and the live numbers its tiles bind to."""
        response = self._http.request("GET", "/home-brief", params=_build_params(user_id=user_id))
        return HomeBriefState.from_dict(response.json())

    def put(self, brief: dict[str, Any], *, user_id: str | None = None) -> HomeBriefState:
        """Replace the whole Brief.

        Shape: ``{"headline": ..., "scopes": [...], "tiles": [...], "sections": {...}}``.
        """
        response = self._http.request(
            "PUT", "/home-brief", json=brief, params=_build_params(user_id=user_id)
        )
        return HomeBriefState.from_dict(response.json())

    def set_prefs(
        self,
        *,
        hidden: list[str] | None = None,
        pinned: list[str] | None = None,
        kept: list[str] | None = None,
        user_id: str | None = None,
    ) -> HomeBriefState:
        """Hide, pin or keep tiles. This is the owner's own view; mates cannot change it.

        ``kept`` names draft tiles you accepted. Leave it out to keep what is already kept.
        """
        body: dict[str, list[str]] = {"hidden": hidden or [], "pinned": pinned or []}
        if kept is not None:
            body["kept"] = kept
        response = self._http.request(
            "PUT",
            "/home-brief/prefs",
            json=body,
            params=_build_params(user_id=user_id),
        )
        return HomeBriefState.from_dict(response.json())

    def rollback(self, *, version: int | None = None, user_id: str | None = None) -> HomeBriefState:
        """Restore an earlier version (default: the one before the current) as a new version."""
        response = self._http.request(
            "POST",
            "/home-brief/rollback",
            json=_build_params(version=version),
            params=_build_params(user_id=user_id),
        )
        return HomeBriefState.from_dict(response.json())

    def versions(self, *, user_id: str | None = None) -> SyncPage[HomeBriefVersion]:
        """The saved versions, newest first (the last 50 are kept, all in one page)."""
        response = self._http.request(
            "GET", "/home-brief/versions", params=_build_params(user_id=user_id)
        )
        body = response.json()
        return SyncPage(
            data=[HomeBriefVersion.from_dict(row) for row in body["data"]],
            has_more=body["has_more"],
        )

"""Removed context resource — undo what an agent removed from saved context."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .._http import seg
from .._types import RemovedContext, RestoredContext, SyncPage
from ._utils import _build_params

if TYPE_CHECKING:
    from .._http import HTTPClient


class RemovedContextItems:
    """client.removed_context — list and restore what agents removed.

    An agent that deletes a memory or a document, or compacts learned context, leaves a
    copy for 30 days. What you delete through the API is not kept, and neither is
    end-user (``user_id``) data.
    """

    def __init__(self, http: HTTPClient):
        self._http = http

    def list(
        self, *, limit: int = 20, starting_after: int | None = None
    ) -> SyncPage[RemovedContext]:
        """What can still be restored, newest first."""
        params = _build_params(limit=limit, starting_after=starting_after)
        body = self._http.request("GET", "/removed-context/", params=params).json()

        def _fetch_next(**kw: object) -> SyncPage[RemovedContext]:
            return self.list(limit=limit, **kw)  # type: ignore[arg-type]

        return SyncPage(
            data=[RemovedContext.from_dict(d) for d in body["data"]],
            has_more=body["has_more"],
            next_starting_after=body.get("next_starting_after"),
            _fetch_next=_fetch_next,
        )

    def restore(self, removed_id: int) -> RestoredContext:
        """Put a removed memory or document back. The restored item has a new id.

        Raises ConflictError (409) when it cannot go back as it is (the list is full,
        the name is taken, or it is a learned-context section: copy its ``content``).
        """
        resp = self._http.request("POST", f"/removed-context/{seg(removed_id)}/restore")
        return RestoredContext.from_dict(resp.json())

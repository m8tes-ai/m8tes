"""Agent requests resource: questions a mate asks the person's own coding agent.

A mate in a run asks something only the agent on the person's machine can see (local tests,
an uncommitted file). The agent lists open requests and answers one; the answer reaches the
asking run as a message from that agent.
"""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Literal

from .._http import seg
from .._types import AgentRequest, SyncPage
from ._utils import _build_params

if TYPE_CHECKING:
    from .._http import HTTPClient


class AgentRequests:
    """client.agent_requests — list, ask, and answer questions mates ask your agent."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def list(
        self,
        *,
        status: Literal["open", "answered", "all"] = "open",
        user_id: str | None = None,
        limit: int = 20,
        starting_after: int | None = None,
    ) -> SyncPage[AgentRequest]:
        """Requests, newest first. Open ones by default."""
        params = _build_params(
            status=None if status == "open" else status,
            user_id=user_id,
            limit=limit,
            starting_after=starting_after,
        )
        body = self._http.request("GET", "/agent-requests", params=params).json()

        def _fetch_next(**kw: object) -> SyncPage[AgentRequest]:
            # Every filter is re-sent: a later page must not widen to the defaults.
            return self.list(status=status, user_id=user_id, limit=limit, **kw)  # type: ignore[arg-type]

        return SyncPage(
            data=[AgentRequest.from_dict(d) for d in body["data"]],
            has_more=body["has_more"],
            next_starting_after=body.get("next_starting_after"),
            _fetch_next=_fetch_next,
        )

    def create(
        self,
        *,
        run_id: int,
        question: str,
        options: builtins.list[str] | None = None,
        user_id: str | None = None,
    ) -> AgentRequest:
        """Ask the person's agent a question on behalf of a run."""
        body: dict = {"run_id": run_id, "question": question}
        if options is not None:
            body["options"] = options
        if user_id is not None:
            body["user_id"] = user_id
        resp = self._http.request("POST", "/agent-requests", json=body)
        return AgentRequest.from_dict(resp.json())

    def get(self, request_id: int, *, user_id: str | None = None) -> AgentRequest:
        """One request, with its answer once it has one."""
        resp = self._http.request(
            "GET", f"/agent-requests/{seg(request_id)}", params=_build_params(user_id=user_id)
        )
        return AgentRequest.from_dict(resp.json())

    def answer(self, request_id: int, *, answer: str, user_id: str | None = None) -> AgentRequest:
        """Answer a request. The answer is queued on the asking run as a message."""
        resp = self._http.request(
            "POST",
            f"/agent-requests/{seg(request_id)}/answer",
            params=_build_params(user_id=user_id),
            json={"answer": answer},
        )
        return AgentRequest.from_dict(resp.json())

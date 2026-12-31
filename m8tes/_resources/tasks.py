"""Tasks resource — reusable task definitions with direct execution."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast

from .._http import seg
from .._streaming import RunStream
from .._types import LessonList, PermissionRequest, Run, SyncPage, Task, TeammateWebhook, Trigger
from ._utils import _build_params, _resolve_agent_id
from .runs import Runs, idempotency_headers

_list = list  # preserve builtin; shadowed by .list() method

# Sentinel distinguishing "not provided" (leave unchanged) from an explicit None
# (send JSON null → reset the toggle to the platform default). Mirrors agents.py.
_UNSET: Any = object()

if TYPE_CHECKING:
    from .._http import HTTPClient


class TaskTriggers:
    """Direct task trigger management for power users."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def create(
        self,
        task_id: int,
        *,
        type: str,
        cron: str | None = None,
        interval_seconds: int | None = None,
        run_at: str | None = None,
        timezone: str = "UTC",
        app: str | None = None,
        trigger_name: str | None = None,
        trigger_config: dict | None = None,
        user_id: str | None = None,
        allowed_senders: list[str] | None = None,
    ) -> Trigger:
        body: dict = {"type": type, "timezone": timezone}
        if cron:
            body["cron"] = cron
        if interval_seconds:
            body["interval_seconds"] = interval_seconds
        if run_at:
            body["run_at"] = run_at
        if app:
            body["app"] = app
        if trigger_name:
            body["trigger_name"] = trigger_name
        if trigger_config is not None:
            body["trigger_config"] = trigger_config
        if user_id:
            body["user_id"] = user_id
        if allowed_senders is not None:
            body["allowed_senders"] = allowed_senders
        # user_id also rides the query string: the endpoint enforces it as end-user
        # scope on the task (404 on mismatch), while the body copy picks whose
        # connected account an app trigger arms.
        resp = self._http.request(
            "POST",
            f"/tasks/{seg(task_id)}/triggers/",
            json=body,
            params=_build_params(user_id=user_id),
        )
        return Trigger.from_dict(resp.json())

    def list(self, task_id: int, *, user_id: str | None = None) -> list[Trigger]:
        resp = self._http.request(
            "GET", f"/tasks/{seg(task_id)}/triggers/", params=_build_params(user_id=user_id)
        )
        body = resp.json()
        items = body["data"] if isinstance(body, dict) and "data" in body else body
        return [Trigger.from_dict(d) for d in items]

    def update(
        self,
        task_id: int,
        trigger_id: str,
        *,
        enabled: bool | None = None,
        cron: str | None = None,
        interval_seconds: int | None = None,
        run_at: str | None = None,
        timezone: str | None = None,
        user_id: str | None = None,
    ) -> Trigger:
        """Update a trigger in place: pause/resume with ``enabled``, or reshape a
        schedule's cron/interval/run_at/timezone — no delete + re-create needed.

        ``cron``, ``interval_seconds`` and ``run_at`` are mutually exclusive; passing one
        clears the others, so a recurring schedule can become a one-off and back."""
        body: dict = {}
        if enabled is not None:
            body["enabled"] = enabled
        if cron is not None:
            body["cron"] = cron
        if interval_seconds is not None:
            body["interval_seconds"] = interval_seconds
        if run_at is not None:
            body["run_at"] = run_at
        if timezone is not None:
            body["timezone"] = timezone
        resp = self._http.request(
            "PATCH",
            f"/tasks/{seg(task_id)}/triggers/{seg(trigger_id)}",
            json=body,
            params=_build_params(user_id=user_id),
        )
        return Trigger.from_dict(resp.json())

    def delete(self, task_id: int, trigger_id: str, *, user_id: str | None = None) -> None:
        self._http.request(
            "DELETE",
            f"/tasks/{seg(task_id)}/triggers/{seg(trigger_id)}",
            params=_build_params(user_id=user_id),
        )


class Tasks:
    """client.tasks — reusable task CRUD (advanced)."""

    def __init__(self, http: HTTPClient):
        self._http = http
        self.triggers = TaskTriggers(http)

    def create(
        self,
        *,
        instructions: str | None = None,
        teammate_id: int | None = None,
        agent_id: int | None = None,
        name: str | None = None,
        tools: list[str] | None = None,
        expected_output: str | None = None,
        goals: str | None = None,
        user_id: str | None = None,
        email_notifications: bool = True,
        webhook: bool = False,
        schedule: str | None = None,
        schedule_timezone: str = "UTC",
        model: str | None = None,
        effort: str | None = None,
        permission_mode: str | None = None,
        workflow_stage: str | None = None,
        enable_memory: bool | None = None,
        enable_history: bool | None = None,
        enable_task_setup_tools: bool | None = None,
        enable_feedback: bool | None = None,
        enable_lessons: bool | None = None,
        event_overlap: str | None = None,
        message: str | None = None,
        prompt: str | None = None,
    ) -> Task:
        """Create a reusable task.

        ``instructions`` is the canonical field. ``message`` and ``prompt`` are
        accepted as aliases (agents often guess the runs.create kwarg).

        The four enable_* fields set this task's default for the built-in tools;
        leave None to inherit the agent default (then the platform default).
        enable_lessons toggles whether the agent accumulates self-improvement
        lessons across this task's runs (task-level, default on).
        event_overlap is what a webhook or app event does while an earlier event's run of
        this task is working or ended in the last few minutes: "join_live_run" (default,
        queue it on that run, so a burst is handled by one run) or "new_run" (one run per
        event, for a task where each event is its own job).

        model/effort override the agent's for this task's runs only; leave None to
        inherit the agent's (then the platform default). Use them to put one costly
        task on a stronger model without moving the agent's other work.
        """
        if instructions is None and message is None and prompt is None:
            raise TypeError(
                "tasks.create() missing required argument: 'instructions' "
                "(aliases: message=, prompt=)"
            )
        provided = [v for v in (instructions, message, prompt) if v is not None]
        if len(set(provided)) > 1:
            raise TypeError(
                "tasks.create() got conflicting values among instructions=/message=/prompt="
            )
        instructions = provided[0]
        teammate_id = _resolve_agent_id(teammate_id, agent_id)
        if teammate_id is None:
            raise ValueError("agent_id (or legacy teammate_id) is required")
        body: dict = {"teammate_id": teammate_id, "instructions": instructions}
        if name is not None:
            body["name"] = name
        if tools is not None:
            body["tools"] = tools
        if expected_output is not None:
            body["expected_output"] = expected_output
        if goals is not None:
            body["goals"] = goals
        if user_id is not None:
            body["user_id"] = user_id
        if enable_memory is not None:
            body["enable_memory"] = enable_memory
        if enable_history is not None:
            body["enable_history"] = enable_history
        if enable_task_setup_tools is not None:
            body["enable_task_setup_tools"] = enable_task_setup_tools
        if enable_feedback is not None:
            body["enable_feedback"] = enable_feedback
        if enable_lessons is not None:
            body["enable_lessons"] = enable_lessons
        if event_overlap is not None:
            body["event_overlap"] = event_overlap
        if not email_notifications:
            body["email_notifications"] = False
        if webhook:
            body["webhook"] = True
        if model is not None:
            body["model"] = model
        if effort is not None:
            body["effort"] = effort
        if permission_mode is not None:
            body["permission_mode"] = permission_mode
        if workflow_stage is not None:
            body["workflow_stage"] = workflow_stage
        if schedule is not None:
            body["schedule"] = schedule
            body["schedule_timezone"] = schedule_timezone
        resp = self._http.request("POST", "/tasks/", json=body)
        return Task.from_dict(resp.json())

    def list(
        self,
        *,
        teammate_id: int | None = None,
        agent_id: int | None = None,
        user_id: str | None = None,
        include_archived: bool = False,
        limit: int = 20,
        starting_after: int | None = None,
    ) -> SyncPage[Task]:
        teammate_id = _resolve_agent_id(teammate_id, agent_id)
        params = _build_params(
            teammate_id=teammate_id, user_id=user_id, limit=limit, starting_after=starting_after
        )
        if include_archived:
            params["include_archived"] = "true"
        resp = self._http.request("GET", "/tasks/", params=params)
        body = resp.json()

        def _fetch_next(**kw: object) -> SyncPage[Task]:
            return self.list(
                teammate_id=teammate_id,
                user_id=user_id,
                include_archived=include_archived,
                limit=limit,
                **kw,  # type: ignore[arg-type]
            )

        return SyncPage(
            data=[Task.from_dict(d) for d in body["data"]],
            has_more=body["has_more"],
            next_starting_after=body.get("next_starting_after"),
            _fetch_next=_fetch_next,
        )

    def get(self, task_id: int, *, user_id: str | None = None) -> Task:
        """Get a task. Pass user_id to scope to one end-user (404 on mismatch)."""
        resp = self._http.request(
            "GET", f"/tasks/{seg(task_id)}", params=_build_params(user_id=user_id)
        )
        return Task.from_dict(resp.json())

    def update(
        self,
        task_id: int,
        *,
        user_id: str | None = None,
        name: str | None = None,
        instructions: str | None = None,
        tools: _list[str] | None = None,
        expected_output: str | None = None,
        goals: str | None = None,
        email_notifications: bool | None = None,
        model: str | None = _UNSET,
        effort: str | None = _UNSET,
        permission_mode: str | None = None,
        enable_memory: bool | None = _UNSET,
        enable_history: bool | None = _UNSET,
        enable_task_setup_tools: bool | None = _UNSET,
        enable_feedback: bool | None = _UNSET,
        enable_lessons: bool | None = None,
        event_overlap: str | None = None,
        status: str | None = None,
        workflow_stage: str | None = None,
    ) -> Task:
        """Update a task (PATCH — omitted fields unchanged).

        ``status`` accepts "enabled" or "disabled" — disabling pauses the task's
        schedules and event triggers; re-enabling re-arms the paused schedules,
        but event triggers stay off until re-enabled explicitly
        (``tasks.triggers.update``). Archiving is ``delete()``, not a status.

        For the four ``enable_*`` built-in tool defaults: omit to leave unchanged,
        pass True/False to pin this task's default, or pass ``None`` to reset that
        toggle back to inherit-from-agent (sends JSON null). Mirrors
        ``agents.update``.

        ``model`` and ``effort`` behave the same way: omit to leave unchanged, pass a
        value to pin this task, or pass ``None`` to clear the pin so the task inherits
        the agent's again.
        """
        body: dict = {}
        if name is not None:
            body["name"] = name
        if instructions is not None:
            body["instructions"] = instructions
        if tools is not None:
            body["tools"] = tools
        if expected_output is not None:
            body["expected_output"] = expected_output
        if goals is not None:
            body["goals"] = goals
        if email_notifications is not None:
            body["email_notifications"] = email_notifications
        # Explicit None -> JSON null -> resets the toggle to inherit-from-agent.
        if enable_memory is not _UNSET:
            body["enable_memory"] = enable_memory
        if enable_history is not _UNSET:
            body["enable_history"] = enable_history
        if enable_task_setup_tools is not _UNSET:
            body["enable_task_setup_tools"] = enable_task_setup_tools
        if enable_feedback is not _UNSET:
            body["enable_feedback"] = enable_feedback
        # enable_lessons is non-null (no reset-to-inherit); send only when set.
        if enable_lessons is not None:
            body["enable_lessons"] = enable_lessons
        # event_overlap is non-null too: send only when set.
        if event_overlap is not None:
            body["event_overlap"] = event_overlap
        # Explicit None -> JSON null -> clears the pin, inheriting the agent's again.
        if model is not _UNSET:
            body["model"] = model
        if effort is not _UNSET:
            body["effort"] = effort
        if permission_mode is not None:
            body["permission_mode"] = permission_mode
        if status is not None:
            body["status"] = status
        if workflow_stage is not None:
            body["workflow_stage"] = workflow_stage
        resp = self._http.request(
            "PATCH", f"/tasks/{seg(task_id)}", json=body, params=_build_params(user_id=user_id)
        )
        return Task.from_dict(resp.json())

    def run(
        self,
        task_id: int,
        *,
        stream: bool = True,
        user_id: str | None = None,
        metadata: dict | None = None,
        memory: bool | None = None,
        history: bool | None = None,
        task_setup_tools: bool | None = None,
        feedback: bool | None = None,
        human_in_the_loop: bool | None = None,
        permission_mode: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        max_turns: int | None = None,
        max_cost_usd: float | None = None,
        idempotency_key: str | None = None,
    ) -> RunStream | Run:
        """Execute a saved task, creating a new run.

        With stream=True (default): returns iterable RunStream of events.
        With stream=False: returns Run immediately (status="running").
            Poll runs.poll(run.id) until status is terminal to get output.

        The agent may ask questions in every mode. Pass human_in_the_loop=False with
        permission_mode="autonomous" to stop it asking.

        The four built-in tool toggles (memory, history, task_setup_tools,
        feedback) are run-level overrides; leave them None to inherit the task
        then agent default (then the platform default, enabled).

        If the saved task is already scoped to an end user, omitting user_id
        inherits that scope. Passing a different user_id is rejected.

        ``max_cost_usd=`` stops this run once it has cost that much, exactly as in
        ``runs.create()``.

        Every call sends an ``Idempotency-Key`` (minted per call unless you pass
        ``idempotency_key=``), so a request that times out can be re-sent without
        starting — or billing — a second run. Pass your own key to keep a retry
        safe across process restarts, e.g. a scheduler's job id.
        """
        body: dict = {"stream": stream}
        if memory is not None:
            body["memory"] = memory
        if history is not None:
            body["history"] = history
        if task_setup_tools is not None:
            body["task_setup_tools"] = task_setup_tools
        if feedback is not None:
            body["feedback"] = feedback
        if user_id is not None:
            body["user_id"] = user_id
        if metadata is not None:
            body["metadata"] = metadata
        if human_in_the_loop is not None:
            body["human_in_the_loop"] = human_in_the_loop
        if permission_mode is not None:
            body["permission_mode"] = permission_mode
        if model is not None:
            body["model"] = model
        if effort is not None:
            body["effort"] = effort
        if max_turns is not None:
            body["max_turns"] = max_turns
        if max_cost_usd is not None:
            body["max_cost_usd"] = max_cost_usd

        headers = idempotency_headers(idempotency_key)
        if stream:
            resp = self._http.stream(
                "POST", f"/tasks/{seg(task_id)}/runs", json=body, headers=headers
            )
            # Shares the create path's replay handling: a replayed streaming call
            # answers with JSON, so join the existing run's stream instead.
            return Runs(self._http)._stream_or_replay(resp, raise_on_error=False)

        resp = self._http.request("POST", f"/tasks/{seg(task_id)}/runs", json=body, headers=headers)
        return Run.from_dict(resp.json())

    def run_and_wait(
        self,
        task_id: int,
        *,
        user_id: str | None = None,
        metadata: dict | None = None,
        memory: bool = True,
        history: bool = True,
        task_setup_tools: bool = True,
        feedback: bool = True,
        human_in_the_loop: bool | None = None,
        permission_mode: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        max_turns: int | None = None,
        max_cost_usd: float | None = None,
        on_approval: Callable[[PermissionRequest], str] | None = None,
        on_question: Callable[[PermissionRequest], dict[str, str]] | None = None,
        poll_interval: float = 2.0,
        poll_timeout: float = 300.0,
    ) -> Run:
        """Execute a task and wait for completion. Returns the finished Run.

        Pass on_approval= and on_question= to handle human-in-the-loop pauses inline.
        """
        run = self.run(
            task_id,
            stream=False,
            user_id=user_id,
            metadata=metadata,
            memory=memory,
            history=history,
            task_setup_tools=task_setup_tools,
            feedback=feedback,
            human_in_the_loop=human_in_the_loop,
            permission_mode=permission_mode,
            model=model,
            effort=effort,
            max_turns=max_turns,
            max_cost_usd=max_cost_usd,
        )
        finished = cast(Run, run)
        # Prefer the API-stamped owner (same rule as runs.create_and_wait).
        return Runs(self._http).wait(
            finished.id,
            user_id=finished.user_id or user_id,
            on_approval=on_approval,
            on_question=on_question,
            interval=poll_interval,
            timeout=poll_timeout,
            cancel_on_timeout=True,
        )

    def delete(self, task_id: int, *, user_id: str | None = None) -> None:
        """Archive a task. Pass user_id to scope to one end-user (404 on mismatch)."""
        self._http.request(
            "DELETE", f"/tasks/{seg(task_id)}", params=_build_params(user_id=user_id)
        )

    def enable_webhook(self, task_id: int, *, user_id: str | None = None) -> TeammateWebhook:
        """Enable (or rotate) the task's webhook trigger. Returns the URL (shown once).

        Calling again generates a fresh token, invalidating the previous URL —
        use this to rotate a leaked webhook URL. Pass user_id to scope to one
        end-user (404 on mismatch).
        """
        resp = self._http.request(
            "POST", f"/tasks/{seg(task_id)}/webhook", params=_build_params(user_id=user_id)
        )
        return TeammateWebhook.from_dict(resp.json())

    def set_webhook_enabled(
        self, task_id: int, *, enabled: bool, user_id: str | None = None
    ) -> TeammateWebhook:
        """Pause or resume the webhook WITHOUT rotating the token — the URL survives.

        Use this to pause for an afternoon; enable_webhook() would mint a new URL
        you'd have to re-distribute, and disable_webhook() destroys the token.
        Enabling requires an existing token (400 otherwise — mint one first).
        """
        resp = self._http.request(
            "PATCH",
            f"/tasks/{seg(task_id)}/webhook",
            json={"enabled": enabled},
            params=_build_params(user_id=user_id),
        )
        return TeammateWebhook.from_dict(resp.json())

    def disable_webhook(self, task_id: int, *, user_id: str | None = None) -> None:
        """Disable the task's webhook trigger. POSTs to the old URL stop starting runs."""
        self._http.request(
            "DELETE", f"/tasks/{seg(task_id)}/webhook", params=_build_params(user_id=user_id)
        )

    # ── Lessons (what the task's agent has learned) ──────────────────────

    def lessons(self, task_id: int) -> LessonList:
        """List the lessons this task's agent has saved for future runs."""
        resp = self._http.request("GET", f"/tasks/{seg(task_id)}/lessons")
        return LessonList.from_dict(resp.json())

    def delete_lesson(self, task_id: int, lesson_id: str) -> LessonList:
        """Delete one saved lesson; returns the remaining lessons."""
        resp = self._http.request("DELETE", f"/tasks/{seg(task_id)}/lessons/{seg(lesson_id)}")
        return LessonList.from_dict(resp.json())

    def clear_lessons(self, task_id: int) -> LessonList:
        """Clear all saved lessons for a task. Returns the now-empty list."""
        resp = self._http.request(
            "POST", f"/tasks/{seg(task_id)}/lessons:clear", params={"confirm": "true"}
        )
        return LessonList.from_dict(resp.json())

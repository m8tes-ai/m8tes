"""Settings resource — account-level configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .._types import AccountSettings

if TYPE_CHECKING:
    from .._http import HTTPClient

# Sentinel so update() can distinguish "omit" from "explicitly set to None"
# (passing None clears a per-end-user cap or the default effort; omitting leaves it unchanged).
_UNSET: Any = object()


class Settings:
    """client.settings — account settings management."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def get(self) -> AccountSettings:
        resp = self._http.request("GET", "/settings/")
        return AccountSettings.from_dict(resp.json())

    def update(
        self,
        *,
        per_end_user_run_limit: int | None = _UNSET,
        per_end_user_cost_limit_cents: int | None = _UNSET,
        per_end_user_rate_per_minute: int | None = _UNSET,
        retention_mode: str | None = None,
        require_end_user_id: bool | None = None,
        approval_email_enabled: bool | None = None,
        approval_slack_enabled: bool | None = None,
        result_email_enabled: bool | None = None,
        result_slack_enabled: bool | None = None,
        preferred_approval_channel: str | None = None,
        result_notify_channel: str | None = None,
        default_effort: str | None = _UNSET,
        auto_delete_after_days: int | None = _UNSET,
        contact_email: str | None = None,
        contact_slack: str | None = None,
        quiet_weekends: bool | None = None,
        contact_timezone: str | None = _UNSET,
        contact_note: str | None = _UNSET,
    ) -> AccountSettings:
        """Update account settings.

        The per-end-user sub-caps bound each of your end-users' (``user_id``) monthly
        runs / metered cost / run-starts-per-minute so one end-user can't drain the
        account budget or burst it — pass
        an int to set, ``None`` to clear, or omit to leave unchanged.
        ``retention_mode`` is ``"standard"`` or ``"metadata_only"``. With
        ``"metadata_only"`` (zero data retention), our database keeps run metadata,
        starting instructions and configuration for new runs, not transcripts,
        outputs or generated reports. We keep tool arguments for paused approvals
        until the run ends, then clear them.
        ``require_end_user_id=True`` turns on strict multi-tenant mode: any request
        that would land in the account-level scope because ``user_id`` was omitted
        is rejected (422) instead of silently assuming the global account scope.
        ``approval_email_enabled=False`` / ``approval_slack_enabled=False`` stop the
        email / Slack DM you get when a run waits on your approval; the run waits in
        the dashboard and ``runs.permissions()`` instead.
        ``result_email_enabled=False`` / ``result_slack_enabled=False`` stop the email /
        Slack DM that brings you the result of a run you started and have not viewed
        5 minutes after it finished; the result waits in the dashboard instead.
        ``preferred_approval_channel`` (``email`` or ``slack``) is tried
        first when a run waits on you. The other places still follow unless their
        switch is off. ``result_notify_channel`` (``email`` or ``slack``) is the
        finished-run place the preferences page shows. Omit either to leave it.
        ``default_effort`` (``low``, ``medium``, ``high``, ``xhigh`` or ``max``) is how hard new
        runs think when no run, task or mate names a depth. A model that cannot go that high
        runs at its own highest depth. It applies to runs in your own account only: runs for
        your end-users (``user_id``) keep the platform default. Pass ``None`` to return to
        the platform default, or omit it to leave it unchanged.
        ``auto_delete_after_days`` (1 to 3650) erases what a finished run stored once it has
        been idle that many days: messages, tool inputs and results, files, reports, approval
        inputs, the starting instruction and the workspace. The run keeps its ids, times,
        tokens and cost. Memories, documents and learned context stay. Pass ``None`` to keep
        runs until you delete them (the default), or omit it to leave it unchanged.
        ``contact_email`` and ``contact_slack`` set what your mates may send you there, and the
        platform enforces it on every send: ``all`` (asks, reports you expect and urgent
        news), ``needs_you`` (only when you must act, or urgent) or ``off``. Sign-in, billing
        and security emails are not affected. ``quiet_weekends=True`` holds everything but
        urgent messages on Saturday and Sunday in ``contact_timezone`` (an IANA name; UTC
        when unset); an approval a run waits on is sent after the weekend. ``contact_note`` is
        a wish the levels cannot express; mates read it.
        Pass ``None`` to clear either of the last two, or omit it to leave it.
        """
        body: dict = {}
        if per_end_user_run_limit is not _UNSET:
            body["per_end_user_run_limit"] = per_end_user_run_limit
        if per_end_user_cost_limit_cents is not _UNSET:
            body["per_end_user_cost_limit_cents"] = per_end_user_cost_limit_cents
        if per_end_user_rate_per_minute is not _UNSET:
            body["per_end_user_rate_per_minute"] = per_end_user_rate_per_minute
        if retention_mode is not None:
            body["retention_mode"] = retention_mode
        if require_end_user_id is not None:
            body["require_end_user_id"] = require_end_user_id
        if approval_email_enabled is not None:
            body["approval_email_enabled"] = approval_email_enabled
        if approval_slack_enabled is not None:
            body["approval_slack_enabled"] = approval_slack_enabled
        if result_email_enabled is not None:
            body["result_email_enabled"] = result_email_enabled
        if result_slack_enabled is not None:
            body["result_slack_enabled"] = result_slack_enabled
        if preferred_approval_channel is not None:
            body["preferred_approval_channel"] = preferred_approval_channel
        if result_notify_channel is not None:
            body["result_notify_channel"] = result_notify_channel
        if default_effort is not _UNSET:
            body["default_effort"] = default_effort
        if auto_delete_after_days is not _UNSET:
            body["auto_delete_after_days"] = auto_delete_after_days
        if contact_email is not None:
            body["contact_email"] = contact_email
        if contact_slack is not None:
            body["contact_slack"] = contact_slack
        if quiet_weekends is not None:
            body["quiet_weekends"] = quiet_weekends
        if contact_timezone is not _UNSET:
            body["contact_timezone"] = contact_timezone
        if contact_note is not _UNSET:
            body["contact_note"] = contact_note
        resp = self._http.request("PATCH", "/settings/", json=body)
        return AccountSettings.from_dict(resp.json())

"""Teammates resource — CRUD for agent personas."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from .._http import seg
from .._types import (
    AgentRepo,
    AgentRepoEnv,
    AgentSystemPrompt,
    EmailInbox,
    FetchmailInbox,
    SlackHomeChannel,
    SyncPage,
    Teammate,
    TeammateDocument,
    TeammateWebhook,
)
from ._utils import _build_params

_list = list  # preserve builtin; shadowed by .list() method

# Sentinel distinguishing "not provided" from an explicit None. Needed for
# fields where the v2 PATCH contract makes null meaningful (model: null clears
# the teammate back to the platform default).
_UNSET: Any = object()

if TYPE_CHECKING:
    from .._http import HTTPClient


class Agents:
    """client.agents (alias: client.teammates) — agent persona CRUD."""

    def __init__(self, http: HTTPClient):
        self._http = http

    def create(
        self,
        *,
        name: str | None = None,
        tools: list[str] | None = None,
        instructions: str | None = None,
        role: str | None = None,
        goals: str | None = None,
        enable_memory: bool | None = None,
        enable_history: bool | None = None,
        enable_task_setup_tools: bool | None = None,
        enable_feedback: bool | None = None,
        enable_self_improvement: bool | None = None,
        wipe_workspace_on_finish: bool | None = None,
        prompt_profile: str | None = None,
        disabled_builtin_tools: list[str] | None = None,
        user_id: str | None = None,
        metadata: dict | None = None,
        allowed_senders: list[str] | None = None,
        inbound_imessage_enabled: bool = False,
        imessage_chat_guid: str | None = None,
        bridge_id: int | None = None,
        allowed_imessage_senders: list[str] | None = None,
        inbound_slack_enabled: bool = False,
        slack_slug: str | None = None,
        slack_channels: list[dict] | None = None,
        allowed_slack_senders: list[str] | None = None,
        email_inbox: bool = False,
        webhook: bool = False,
        default_permission_mode: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        from_template: str | None = None,
        group_id: int | None = None,
    ) -> Teammate:
        """Create a teammate.

        Two modes:
        - Custom: provide name, instructions, tools, etc.
        - Templated: provide ``from_template="ppc-manager"`` to enable a pre-built
          persona. Improvements we ship to the template flow through automatically
          on subsequent reads, unless you customize the field via ``update()``
          (which routes through per-field overrides). ``user_id``, ``metadata``,
          ``default_permission_mode``, and ``model`` may co-exist with
          ``from_template``; the persona fields (name, instructions, tools, …)
          raise 400 with ``error.details.error_code = "from_template_conflict"``.
        """
        body: dict = {}
        if name is not None:
            body["name"] = name
        if tools is not None:
            body["tools"] = tools
        if instructions is not None:
            body["instructions"] = instructions
        if role is not None:
            body["role"] = role
        if goals is not None:
            body["goals"] = goals
        if enable_memory is not None:
            body["enable_memory"] = enable_memory
        if enable_history is not None:
            body["enable_history"] = enable_history
        if enable_task_setup_tools is not None:
            body["enable_task_setup_tools"] = enable_task_setup_tools
        if enable_feedback is not None:
            body["enable_feedback"] = enable_feedback
        if enable_self_improvement is not None:
            body["enable_self_improvement"] = enable_self_improvement
        if wipe_workspace_on_finish is not None:
            body["wipe_workspace_on_finish"] = wipe_workspace_on_finish
        if prompt_profile is not None:
            body["prompt_profile"] = prompt_profile
        if disabled_builtin_tools is not None:
            body["disabled_builtin_tools"] = disabled_builtin_tools
        if user_id is not None:
            body["user_id"] = user_id
        if metadata is not None:
            body["metadata"] = metadata
        if allowed_senders is not None:
            body["allowed_senders"] = allowed_senders
        if inbound_imessage_enabled:
            body["inbound_imessage_enabled"] = True
        if imessage_chat_guid is not None:
            body["imessage_chat_guid"] = imessage_chat_guid
        if bridge_id is not None:
            body["bridge_id"] = bridge_id
        if allowed_imessage_senders is not None:
            body["allowed_imessage_senders"] = allowed_imessage_senders
        if inbound_slack_enabled:
            body["inbound_slack_enabled"] = True
        if slack_slug is not None:
            body["slack_slug"] = slack_slug
        if slack_channels is not None:
            body["slack_channels"] = slack_channels
        if allowed_slack_senders is not None:
            body["allowed_slack_senders"] = allowed_slack_senders
        if email_inbox:
            body["email_inbox"] = True
        if webhook:
            body["webhook"] = True
        if default_permission_mode is not None:
            body["default_permission_mode"] = default_permission_mode
        if model is not None:
            body["model"] = model
        if effort is not None:
            body["effort"] = effort
        if from_template is not None:
            body["from_template"] = from_template
        if group_id is not None:
            body["group_id"] = group_id
        resp = self._http.request("POST", "/agents/", json=body)
        return Teammate.from_dict(resp.json())

    def list(
        self,
        *,
        user_id: str | None = None,
        limit: int = 20,
        starting_after: int | None = None,
        include_archived: bool = False,
        fields: str | None = None,
    ) -> SyncPage[Teammate]:
        """List agents. Pass ``fields="summary"`` for a slim roster projection."""
        params = _build_params(
            user_id=user_id,
            limit=limit,
            starting_after=starting_after,
            include_archived="true" if include_archived else None,
            fields=fields,
        )
        resp = self._http.request("GET", "/agents/", params=params)
        body = resp.json()

        def _fetch_next(**kw: object) -> SyncPage[Teammate]:
            return self.list(
                user_id=user_id,
                include_archived=include_archived,
                limit=limit,
                fields=fields,
                **kw,  # type: ignore[arg-type]
            )

        return SyncPage(
            data=[Teammate.from_dict(d) for d in body["data"]],
            has_more=body["has_more"],
            next_starting_after=body.get("next_starting_after"),
            _fetch_next=_fetch_next,
        )

    def get(self, agent_id: int, *, user_id: str | None = None) -> Teammate:
        """Get a teammate. Pass user_id to scope to one end-user (404 on mismatch)."""
        resp = self._http.request(
            "GET", f"/agents/{seg(agent_id)}", params=_build_params(user_id=user_id)
        )
        return Teammate.from_dict(resp.json())

    def update(
        self,
        agent_id: int,
        *,
        user_id: str | None = None,
        name: str | None = None,
        instructions: str | None = None,
        tools: _list[str] | None = None,
        role: str | None = None,
        goals: str | None = None,
        metadata: dict | None = None,
        display_order: int | None = _UNSET,
        look: str | None = _UNSET,
        group_id: int | None = _UNSET,
        visibility: Literal["personal", "organization"] | None = None,
        allowed_senders: _list[str] | None = None,
        inbound_imessage_enabled: bool | None = None,
        imessage_chat_guid: str | None = None,
        bridge_id: int | None = None,
        allowed_imessage_senders: _list[str] | None = None,
        inbound_slack_enabled: bool | None = None,
        slack_slug: str | None = None,
        slack_channels: _list[dict] | None = None,
        allowed_slack_senders: _list[str] | None = None,
        default_permission_mode: str | None = None,
        model: str | None = _UNSET,
        effort: str | None = _UNSET,
        enable_memory: bool | None = _UNSET,
        enable_history: bool | None = _UNSET,
        enable_task_setup_tools: bool | None = _UNSET,
        enable_feedback: bool | None = _UNSET,
        enable_self_improvement: bool | None = _UNSET,
        wipe_workspace_on_finish: bool | None = None,
        prompt_profile: str | None = _UNSET,
        disabled_builtin_tools: _list[str] | None = _UNSET,
    ) -> Teammate:
        """Update a teammate (PATCH semantics — omitted fields stay unchanged).

        ``model`` is special: passing ``model=None`` explicitly CLEARS the
        teammate back to the platform default (sends JSON null), while omitting
        it leaves the model unchanged. This mirrors the v2 contract, where null
        is a meaningful model state — deliberately unlike
        ``default_permission_mode``, where None means leave-unchanged.

        The four ``enable_*`` built-in tool defaults follow the same null-is-
        meaningful rule: pass ``enable_memory=None`` to reset that toggle back to
        the platform default (inherit), pass True/False to pin it, or omit to
        leave it unchanged.
        """
        body: dict = {}
        if name is not None:
            body["name"] = name
        if instructions is not None:
            body["instructions"] = instructions
        if tools is not None:
            body["tools"] = tools
        if role is not None:
            body["role"] = role
        if goals is not None:
            body["goals"] = goals
        if metadata is not None:
            body["metadata"] = metadata
        # Null is meaningful (like model): display_order=None sends JSON null, which
        # CLEARS the manual position back to creation order; omitting leaves it alone.
        if display_order is not _UNSET:
            body["display_order"] = display_order
        # look=None sends JSON null: back to the look the agent was dealt.
        if look is not _UNSET:
            body["look"] = look
        if group_id is not _UNSET:
            body["group_id"] = group_id
        if visibility is not None:
            body["visibility"] = visibility
        if allowed_senders is not None:
            body["allowed_senders"] = allowed_senders
        if inbound_imessage_enabled is not None:
            body["inbound_imessage_enabled"] = inbound_imessage_enabled
        if imessage_chat_guid is not None:
            body["imessage_chat_guid"] = imessage_chat_guid
        if bridge_id is not None:
            body["bridge_id"] = bridge_id
        if allowed_imessage_senders is not None:
            body["allowed_imessage_senders"] = allowed_imessage_senders
        if inbound_slack_enabled is not None:
            body["inbound_slack_enabled"] = inbound_slack_enabled
        if slack_slug is not None:
            body["slack_slug"] = slack_slug
        if slack_channels is not None:
            body["slack_channels"] = slack_channels
        if allowed_slack_senders is not None:
            body["allowed_slack_senders"] = allowed_slack_senders
        if default_permission_mode is not None:
            body["default_permission_mode"] = default_permission_mode
        if model is not _UNSET:
            body["model"] = model  # explicit None -> JSON null -> clears to default
        if effort is not _UNSET:
            body["effort"] = effort  # explicit None -> JSON null -> clears to default
        # Explicit None -> JSON null -> resets the toggle to the platform default.
        if enable_memory is not _UNSET:
            body["enable_memory"] = enable_memory
        if enable_history is not _UNSET:
            body["enable_history"] = enable_history
        if enable_task_setup_tools is not _UNSET:
            body["enable_task_setup_tools"] = enable_task_setup_tools
        if enable_feedback is not _UNSET:
            body["enable_feedback"] = enable_feedback
        if enable_self_improvement is not _UNSET:
            body["enable_self_improvement"] = enable_self_improvement
        if wipe_workspace_on_finish is not None:
            body["wipe_workspace_on_finish"] = wipe_workspace_on_finish
        if prompt_profile is not _UNSET:
            body["prompt_profile"] = prompt_profile
        if disabled_builtin_tools is not _UNSET:
            body["disabled_builtin_tools"] = disabled_builtin_tools
        resp = self._http.request(
            "PATCH",
            f"/agents/{seg(agent_id)}",
            json=body,
            params=_build_params(user_id=user_id),
        )
        return Teammate.from_dict(resp.json())

    def system_prompt(self, agent_id: int, *, user_id: str | None = None) -> AgentSystemPrompt:
        """Read the exact system prompt this agent's next run will receive.

        Total transparency about what we inject: it renders the real prompt through the
        real builder, so it cannot drift from what actually runs. Use it to confirm that a
        `prompt_profile="bare"` agent carries none of our branding before you embed it.

        Per-run context (memories, documents, connected tools, the triggering channel) is
        resolved at run time and is not included.
        """
        resp = self._http.request(
            "GET",
            f"/agents/{seg(agent_id)}/system-prompt",
            params=_build_params(user_id=user_id),
        )
        return AgentSystemPrompt.from_dict(resp.json())

    def delete(self, agent_id: int, *, user_id: str | None = None) -> None:
        """Archive a teammate. Pass user_id to scope to one end-user (404 on mismatch)."""
        self._http.request(
            "DELETE", f"/agents/{seg(agent_id)}", params=_build_params(user_id=user_id)
        )

    def list_documents(
        self, agent_id: int, *, user_id: str | None = None
    ) -> _list[TeammateDocument]:
        """List the teammate's persistent documents (metadata only, no content)."""
        resp = self._http.request(
            "GET",
            f"/agents/{seg(agent_id)}/documents",
            params=_build_params(user_id=user_id),
        )
        return [TeammateDocument.from_dict(d) for d in resp.json()["data"]]

    def get_document(
        self, agent_id: int, name: str, *, user_id: str | None = None
    ) -> TeammateDocument:
        """Read one teammate document (e.g. "latest-report") including its content."""
        resp = self._http.request(
            "GET",
            f"/agents/{seg(agent_id)}/documents/{seg(name)}",
            params=_build_params(user_id=user_id),
        )
        return TeammateDocument.from_dict(resp.json())

    def list_repos(self, agent_id: int, *, user_id: str | None = None) -> SyncPage[AgentRepo]:
        """Repositories this agent can work in (inherits account install when empty)."""
        resp = self._http.request(
            "GET",
            f"/agents/{seg(agent_id)}/repos",
            params=_build_params(user_id=user_id),
        )
        body = resp.json()
        return SyncPage(
            data=[AgentRepo.from_dict(d) for d in body["data"]],
            has_more=body.get("has_more", False),
            next_starting_after=body.get("next_starting_after"),
        )

    def configure_repo(
        self,
        agent_id: int,
        *,
        repo_full_name: str,
        mode: str | None = None,
        user_id: str | None = None,
    ) -> AgentRepo:
        """Bind a repository to this agent. ``repo_id`` is resolved from GitHub."""
        payload: dict[str, str] = {"repo_full_name": repo_full_name}
        if mode is not None:
            payload["mode"] = mode
        resp = self._http.request(
            "POST",
            f"/agents/{seg(agent_id)}/repos",
            params=_build_params(user_id=user_id),
            json=payload,
        )
        return AgentRepo.from_dict(resp.json())

    def approve_repo_commands(
        self,
        agent_id: int,
        repo_id: int,
        *,
        commands_digest: str,
        user_id: str | None = None,
    ) -> AgentRepo:
        """Approve setup/test/lint commands for the digest returned on the repo."""
        resp = self._http.request(
            "POST",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/approve-commands",
            params=_build_params(user_id=user_id),
            json={"commands_digest": commands_digest},
        )
        return AgentRepo.from_dict(resp.json())

    def clear_repo_commands(
        self, agent_id: int, repo_id: int, *, user_id: str | None = None
    ) -> AgentRepo:
        """Clear proposed commands without removing the repo binding."""
        resp = self._http.request(
            "DELETE",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/commands",
            params=_build_params(user_id=user_id),
        )
        return AgentRepo.from_dict(resp.json())

    def remove_repo(self, agent_id: int, repo_id: int, *, user_id: str | None = None) -> None:
        """Unconfigure one repo. The account GitHub install stays connected."""
        self._http.request(
            "DELETE",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}",
            params=_build_params(user_id=user_id),
        )

    def set_repo_env(
        self,
        agent_id: int,
        repo_id: int,
        *,
        env: dict[str, str],
        user_id: str | None = None,
    ) -> AgentRepoEnv:
        """Replace the secrets a coding run on this repo may read (its ``.env``).

        Values are write-only: the response and every later read return key names and
        rotation times only. A key omitted from ``env`` is removed.
        """
        resp = self._http.request(
            "PUT",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/env",
            params=_build_params(user_id=user_id),
            json={"env": env},
        )
        return AgentRepoEnv.from_dict(resp.json())

    def get_repo_env(
        self, agent_id: int, repo_id: int, *, user_id: str | None = None
    ) -> AgentRepoEnv:
        """Key names stored for this repo and when each was last set. Never the values."""
        resp = self._http.request(
            "GET",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/env",
            params=_build_params(user_id=user_id),
        )
        return AgentRepoEnv.from_dict(resp.json())

    def set_repo_env_key(
        self,
        agent_id: int,
        repo_id: int,
        key: str,
        value: str,
        *,
        user_id: str | None = None,
    ) -> AgentRepoEnv:
        """Add or replace one stored secret, leaving the others as they are. Write-only."""
        resp = self._http.request(
            "PUT",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/env/{seg(key)}",
            params=_build_params(user_id=user_id),
            json={"value": value},
        )
        return AgentRepoEnv.from_dict(resp.json())

    def delete_repo_env_key(
        self, agent_id: int, repo_id: int, key: str, *, user_id: str | None = None
    ) -> None:
        """Remove one stored secret by name."""
        self._http.request(
            "DELETE",
            f"/agents/{seg(agent_id)}/repos/{seg(repo_id)}/env/{seg(key)}",
            params=_build_params(user_id=user_id),
        )

    def disable(self, agent_id: int, *, user_id: str | None = None) -> Teammate:
        """Pause a teammate without archiving: schedules stop firing (reversibly)
        and the teammate stays listed. Reverse with enable()."""
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/disable", params=_build_params(user_id=user_id)
        )
        return Teammate.from_dict(resp.json())

    def enable(self, agent_id: int, *, user_id: str | None = None) -> Teammate:
        """Re-enable a paused teammate and re-arm the schedules the disable paused."""
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/enable", params=_build_params(user_id=user_id)
        )
        return Teammate.from_dict(resp.json())

    def unarchive(self, agent_id: int, *, user_id: str | None = None) -> Teammate:
        """Restore an archived (deleted) teammate — it comes back disabled (paused),
        with its schedules still off. Call enable() and re-enable schedules to
        resume work. List archived teammates with list(include_archived=True)."""
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/unarchive", params=_build_params(user_id=user_id)
        )
        return Teammate.from_dict(resp.json())

    def reset(
        self, agent_id: int, *, fields: _list[str] | None = None, user_id: str | None = None
    ) -> _list[str]:
        """Clear customer overrides on a template-linked teammate.

        Templated teammates store user customizations in an overrides JSON; this
        clears the named keys (or all of them when ``fields`` is None), letting
        future template updates flow through to the reset fields again. On
        non-templated teammates returns an empty list (no overrides to clear).

        Returns the list of fields actually reset.

        `list` is shadowed by the ``.list()`` method on this class; ``_list`` is
        the module-level alias for ``builtins.list`` (see top of file).
        """
        body: dict = {}
        if fields is not None:
            body["fields"] = fields
        resp = self._http.request(
            "POST",
            f"/agents/{seg(agent_id)}/reset",
            json=body,
            params=_build_params(user_id=user_id),
        )
        return _list(resp.json().get("reset_fields", []))

    def enable_webhook(self, agent_id: int, *, user_id: str | None = None) -> TeammateWebhook:
        """Enable (or rotate) the webhook trigger. Returns the URL (shown once).

        Calling again mints a fresh token, invalidating the previous URL — the rotation
        path for a leaked whk_ URL. Pass user_id to scope to one end-user (404 on mismatch).
        """
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/webhook", params=_build_params(user_id=user_id)
        )
        return TeammateWebhook.from_dict(resp.json())

    def set_webhook_enabled(
        self, agent_id: int, *, enabled: bool, user_id: str | None = None
    ) -> TeammateWebhook:
        """Pause or resume the webhook WITHOUT rotating the token — the URL survives.

        Use this to pause for an afternoon; enable_webhook() would mint a new URL you'd
        have to re-distribute, and disable_webhook() destroys the token outright.
        """
        resp = self._http.request(
            "PATCH",
            f"/agents/{seg(agent_id)}/webhook",
            json={"enabled": enabled},
            params=_build_params(user_id=user_id),
        )
        return TeammateWebhook.from_dict(resp.json())

    def disable_webhook(self, agent_id: int, *, user_id: str | None = None) -> None:
        """Disable webhook trigger on a teammate. The token is destroyed, not paused."""
        self._http.request(
            "DELETE", f"/agents/{seg(agent_id)}/webhook", params=_build_params(user_id=user_id)
        )

    def enable_email_inbox(self, agent_id: int, *, user_id: str | None = None) -> EmailInbox:
        """Enable email inbox on a teammate. Returns the email address."""
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/email-inbox", params=_build_params(user_id=user_id)
        )
        return EmailInbox.from_dict(resp.json())

    def disable_email_inbox(self, agent_id: int, *, user_id: str | None = None) -> None:
        """Disable email inbox on a teammate."""
        self._http.request(
            "DELETE",
            f"/agents/{seg(agent_id)}/email-inbox",
            params=_build_params(user_id=user_id),
        )

    def create_slack_channel(self, agent_id: int) -> SlackHomeChannel:
        """Give a teammate its own private Slack channel (owner invited). Idempotent."""
        resp = self._http.request("POST", f"/agents/{seg(agent_id)}/slack-channel")
        return SlackHomeChannel.from_dict(resp.json())

    def enable_fetchmail(self, agent_id: int, *, user_id: str | None = None) -> FetchmailInbox:
        """Enable read-only email inbox on a teammate. Returns the email address."""
        resp = self._http.request(
            "POST", f"/agents/{seg(agent_id)}/fetchmail", params=_build_params(user_id=user_id)
        )
        return FetchmailInbox.from_dict(resp.json())

    def disable_fetchmail(self, agent_id: int, *, user_id: str | None = None) -> None:
        """Disable read-only email inbox on a teammate."""
        self._http.request(
            "DELETE", f"/agents/{seg(agent_id)}/fetchmail", params=_build_params(user_id=user_id)
        )


# Permanent back-compat alias — client.teammates keeps working forever.
Teammates = Agents

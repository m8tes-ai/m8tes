"""Dataclass models mirroring v2 API response schemas."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Generic, Literal, NotRequired, TypedDict, TypeVar

T = TypeVar("T")
GroupMemberRole = Literal["viewer", "runner", "editor"]


class PermissionMode(StrEnum):
    """Permission modes for controlling tool access during runs.

    Use these constants instead of raw strings when setting permission_mode.
    """

    AUTONOMOUS = "autonomous"
    APPROVAL = "approval"
    PLAN = "plan"


@dataclass
class SyncPage(Generic[T]):
    """Paginated list response matching the backend ListResponse envelope."""

    data: list[T]
    has_more: bool
    # Keep _fetch_next before next_starting_after so SyncPage(data, has_more, fetcher)
    # positional callers still bind the fetcher correctly (dataclass field order is ABI).
    _fetch_next: Callable[..., SyncPage[T]] | None = field(default=None, repr=False)
    next_starting_after: int | str | None = None

    def __iter__(self) -> Iterator[T]:
        """Iterate the CURRENT page's items (`for agent in client.agents.list()`),
        matching the docs and Stripe-style page semantics. Cross-page iteration
        stays explicit via auto_paging_iter(). (2026-08-16 executable-docs gate:
        the documented loop raised TypeError — docs and SDK disagreed.)"""
        return iter(self.data)

    def auto_paging_iter(self) -> Iterator[T]:
        """Iterate through all pages automatically."""
        page: SyncPage[T] = self
        seen: set[Any] = set()
        while True:
            yield from page.data
            if not page.has_more or not page.data or not page._fetch_next:
                break
            cursor: Any = page.next_starting_after
            if cursor is None:
                last: Any = page.data[-1]
                # Most SDK resources use integer `id` cursors. App pages use `name`.
                # Account trigger lists use task_id:id composite cursors.
                cursor = getattr(last, "pagination_cursor", None)
                if cursor is None:
                    cursor = getattr(last, "id", None)
                if cursor is None:
                    cursor = getattr(last, "name", None)
            if cursor is None or cursor in seen:
                # Same defense as packages/sdk Page: a non-advancing cursor would
                # otherwise spin forever (cache/replica lag / buggy has_more).
                break
            seen.add(cursor)
            page = page._fetch_next(starting_after=cursor)


@dataclass
class NeedsYouItem:
    """One run a human needs to look at.

    Deliberately narrow: no message bodies, no tokens, and never the typed prompt.
    The iOS companion renders these on the Lock Screen, which is public — so the
    server withholds the prompt rather than trusting each client to.
    """

    run_id: int
    title: str
    mate_name: str

    @classmethod
    def from_dict(cls, data: dict) -> NeedsYouItem:
        return cls(
            run_id=data["run_id"],
            title=data["title"],
            mate_name=data["mate_name"],
        )


@dataclass
class NeedsYou:
    """Compact "waiting on a human" summary.

    ``count`` is the whole set; ``items`` is only the top few, ordered the way
    ``runs.list(sort="priority")`` orders them. Do not infer "nothing waiting"
    from an empty ``items`` — check ``count``.
    """

    count: int
    items: list[NeedsYouItem]

    @classmethod
    def from_dict(cls, data: dict) -> NeedsYou:
        return cls(
            count=data["count"],
            items=[NeedsYouItem.from_dict(i) for i in data.get("items", [])],
        )


@dataclass
class ModelPricing:
    """USD price per MILLION tokens (from the same table that bills runs).

    ``cache_read``/``cache_write`` are the prompt-cache rates: on Anthropic models cache_read is
    discounted and cache_write a premium; on providers without prompt caching both equal the input
    rate (so an estimate never under-counts).
    """

    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    cache_write_per_mtok: float
    currency: str = "usd"

    @classmethod
    def from_dict(cls, data: dict) -> ModelPricing:
        return cls(
            input_per_mtok=data["input_per_mtok"],
            output_per_mtok=data["output_per_mtok"],
            cache_read_per_mtok=data["cache_read_per_mtok"],
            cache_write_per_mtok=data["cache_write_per_mtok"],
            currency=data.get("currency", "usd"),
        )


@dataclass
class Model:
    """A selectable model. Pass ``id`` as ``model`` on an agent or a run."""

    id: str
    name: str
    description: str
    provider: str  # "anthropic", "openai", … — who serves it
    default: bool  # used when ``model`` is omitted / null
    # Highest effort tier the model accepts ("max" Claude, "high" others);
    # higher requested effort is clamped, never rejected.
    max_effort: str = "max"
    pricing: ModelPricing | None = None
    concrete_id: str | None = None
    # True when this account can pin and fund runs on this model right now.
    runnable: bool = True
    zdr_supported: bool | None = None
    zdr: bool | None = None  # deprecated alias of zdr_supported
    zdr_providers: list[str] | None = None
    retention_note: str | None = None
    # A connected plan offering this model, rechecked at dispatch.
    subscription_provider: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Model:
        pricing = data.get("pricing")
        return cls(
            id=data["id"],
            name=data["name"],
            description=data["description"],
            provider=data.get("provider", "unknown"),
            default=data["default"],
            max_effort=data.get("max_effort", "max"),
            pricing=ModelPricing.from_dict(pricing) if pricing else None,
            concrete_id=data.get("concrete_id"),
            runnable=bool(data["runnable"]) if "runnable" in data else True,
            zdr_supported=data.get("zdr_supported"),
            zdr=data.get("zdr"),
            zdr_providers=data.get("zdr_providers"),
            retention_note=data.get("retention_note"),
            subscription_provider=data.get("subscription_provider"),
        )


@dataclass
class ModelConnectionPlanWindow:
    """One usage window of a connected plan, from the last reading still ahead."""

    kind: str
    used: float
    resets_at: str
    observed_at: str

    @classmethod
    def from_dict(cls, data: dict) -> ModelConnectionPlanWindow | None:
        kind = data.get("kind")
        used = data.get("used")
        resets_at = data.get("resets_at")
        observed_at = data.get("observed_at")
        if (
            not isinstance(kind, str)
            or isinstance(used, bool)
            or not isinstance(used, int | float)
            or not isinstance(resets_at, str)
            or not isinstance(observed_at, str)
        ):
            return None
        return cls(kind=kind, used=float(used), resets_at=resets_at, observed_at=observed_at)


@dataclass
class ModelConnectionPlanState:
    """What the platform already knows about one connected plan. Read-only.

    A ``None`` (or a zero ``refusals_14d``) means not known, never that the plan is fine.
    ``windows`` is empty when no reading is still ahead: a passed reset is not 0.
    """

    reopens_at: str | None = None
    reopens_source: str | None = None  # "stated_window" | "cooldown"
    last_refused_at: str | None = None
    last_refused_reason: str | None = None  # "model_unavailable": the plan does not serve it
    last_refused_model: str | None = None
    refusals_14d: int = 0
    last_served_run_at: str | None = None
    windows: list[ModelConnectionPlanWindow] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> ModelConnectionPlanState:
        windows: list[ModelConnectionPlanWindow] = []
        raw = data.get("windows")
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                window = ModelConnectionPlanWindow.from_dict(item)
                if window is not None:
                    windows.append(window)
        return cls(
            reopens_at=data.get("reopens_at"),
            reopens_source=data.get("reopens_source"),
            last_refused_at=data.get("last_refused_at"),
            last_refused_reason=data.get("last_refused_reason"),
            last_refused_model=data.get("last_refused_model"),
            refusals_14d=int(data.get("refusals_14d") or 0),
            last_served_run_at=data.get("last_served_run_at"),
            windows=windows,
        )


@dataclass
class ModelConnectionAccount:
    """One connected subscription account. A provider may have several."""

    id: int
    status: str
    account_label: str | None = None
    account_email: str | None = None
    expires_at: str | None = None
    created_at: str | None = None
    # Returned by ``list()``; ``None`` on the responses to connecting or disconnecting.
    state: ModelConnectionPlanState | None = None

    @classmethod
    def from_dict(cls, data: dict) -> ModelConnectionAccount:
        state = data.get("state")
        return cls(
            id=int(data["id"]),
            status=data["status"],
            account_label=data.get("account_label"),
            account_email=data.get("account_email"),
            expires_at=data.get("expires_at"),
            created_at=data.get("created_at"),
            state=ModelConnectionPlanState.from_dict(state) if isinstance(state, dict) else None,
        )


@dataclass
class ModelConnection:
    """Write-only account OAuth connection status for a model provider."""

    provider: str
    display_name: str
    connected: bool
    is_default: bool = False
    status: str | None = None
    account_label: str | None = None
    expires_at: str | None = None
    default_model: str | None = None
    resolved_default_model: str | None = None
    provider_default_model: str | None = None
    accounts: list[ModelConnectionAccount] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> ModelConnection:
        return cls(
            provider=data["provider"],
            display_name=data["display_name"],
            connected=bool(data["connected"]),
            is_default=bool(data.get("is_default", False)),
            status=data.get("status"),
            account_label=data.get("account_label"),
            expires_at=data.get("expires_at"),
            default_model=data.get("default_model"),
            resolved_default_model=data.get("resolved_default_model"),
            provider_default_model=data.get("provider_default_model"),
            accounts=[ModelConnectionAccount.from_dict(a) for a in data.get("accounts") or []],
        )


@dataclass
class ApplyPreferredModelResult:
    """Result of apply-default: a connected model provider, or ``m8tes`` inference on Teams."""

    provider: str
    model: str
    affected_mate_count: int

    @classmethod
    def from_dict(cls, data: dict) -> ApplyPreferredModelResult:
        return cls(
            provider=data["provider"],
            model=data["model"],
            affected_mate_count=int(data["affected_mate_count"]),
        )


@dataclass
class ModelAuthorization:
    """A short-lived provider-native device authorization session."""

    provider: str
    state: str
    status: str
    authorization_url: str | None = None
    user_code: str | None = None
    expires_at: str | None = None
    interval_seconds: int = 5

    @classmethod
    def from_dict(cls, data: dict) -> ModelAuthorization:
        return cls(
            provider=data["provider"],
            state=data["state"],
            status=data["status"],
            authorization_url=data.get("authorization_url"),
            user_code=data.get("user_code"),
            expires_at=data.get("expires_at"),
            interval_seconds=data.get("interval_seconds", 5),
        )


@dataclass
class AgentSystemPrompt:
    """The standing system prompt an agent runs with, verbatim."""

    prompt_profile: str
    profile_description: str
    system_prompt: str
    characters: int

    @classmethod
    def from_dict(cls, data: dict) -> AgentSystemPrompt:
        return cls(
            prompt_profile=data.get("prompt_profile") or "platform",
            profile_description=data.get("profile_description", ""),
            system_prompt=data.get("system_prompt", ""),
            characters=data.get("characters", 0),
        )


@dataclass
class Teammate:
    """An agent persona with tools and instructions (canonical name: Agent)."""

    id: int
    name: str
    instructions: str | None
    tools: list[str]
    role: str | None
    goals: str | None
    user_id: str | None
    metadata: dict | None
    allowed_senders: list[str] | None
    default_permission_mode: str
    status: str
    created_at: str
    updated_at: str | None = None
    # Added 2026-08-02 — template provenance + org visibility.
    template_slug: str | None = None
    visibility: str | None = None
    can_manage: bool = False
    can_execute: bool = False
    can_share: bool = False
    inbound_email_enabled: bool = False
    email_address: str | None = None
    inbound_imessage_enabled: bool = False
    imessage_chat_guid: str | None = None
    bridge_id: int | None = None
    allowed_imessage_senders: list[str] | None = None
    inbound_slack_enabled: bool = False
    slack_slug: str | None = None
    slack_channels: list | None = None
    allowed_slack_senders: list[str] | None = None
    fetchmail_enabled: bool = False
    fetchmail_address: str | None = None
    webhook_enabled: bool = False
    webhook_url: str | None = None
    # Claude model alias ("sonnet" | "opus"); None = platform default.
    model: str | None = None
    # Reasoning effort ("low"|"medium"|"high"|"xhigh"|"max"); None = platform
    # default (high; each model's ceiling is Model.max_effort).
    effort: str | None = None
    # Built-in tool defaults; None = inherit the platform default (enabled).
    enable_memory: bool | None = None
    enable_history: bool | None = None
    enable_task_setup_tools: bool | None = None
    enable_feedback: bool | None = None
    # When True, the agent runs a weekly review-and-improve task over its own runs.
    enable_self_improvement: bool | None = None
    # "platform" (default) or "bare". "bare" is the embedding profile: the agent never
    # names m8tes, never calls itself a Mate, is never told our billing model, and cannot
    # load m8tes' own Agent Skills. Capabilities and safety rules are unchanged.
    prompt_profile: str = "platform"
    # Built-in tools this agent is NOT given, by name from GET /api/v2/built-in-tools.
    disabled_builtin_tools: list = field(default_factory=list)
    # Manual roster position (lower sorts first); None until the user places it.
    # Sort by COALESCE(display_order, id) ascending.
    display_order: int | None = None
    # Mate Group membership (optional); see client.groups.
    group_id: int | None = None
    group_name: str | None = None
    # Activity/liveness (reads only): when this agent's most recent run (last 90
    # days) last did anything (None = idle longer), how many runs are executing
    # or awaiting approval right now, and active_run_id when exactly one is live.
    # Non-zero active_run_count = live; message with client.runs.reply(run_id,
    # message) — the reply queues (delivery="queued").
    last_active_at: str | None = None
    active_run_count: int = 0
    active_run_id: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Teammate:
        return cls(
            id=data["id"],
            name=data["name"],
            instructions=data.get("instructions"),
            tools=data.get("tools", []),
            role=data.get("role"),
            goals=data.get("goals"),
            user_id=data.get("user_id"),
            metadata=data.get("metadata"),
            allowed_senders=data.get("allowed_senders"),
            default_permission_mode=data.get("default_permission_mode", "autonomous"),
            inbound_email_enabled=data.get("inbound_email_enabled", False),
            template_slug=data.get("template_slug"),
            visibility=data.get("visibility"),
            can_manage=bool(data.get("can_manage", False)),
            can_execute=bool(data.get("can_execute", False)),
            can_share=bool(data.get("can_share", False)),
            email_address=data.get("email_address"),
            inbound_imessage_enabled=data.get("inbound_imessage_enabled", False),
            imessage_chat_guid=data.get("imessage_chat_guid"),
            bridge_id=data.get("bridge_id"),
            allowed_imessage_senders=data.get("allowed_imessage_senders"),
            inbound_slack_enabled=data.get("inbound_slack_enabled", False),
            slack_slug=data.get("slack_slug"),
            slack_channels=data.get("slack_channels") or [],
            allowed_slack_senders=data.get("allowed_slack_senders"),
            fetchmail_enabled=data.get("fetchmail_enabled", False),
            fetchmail_address=data.get("fetchmail_address"),
            webhook_enabled=data.get("webhook_enabled", False),
            webhook_url=data.get("webhook_url"),
            model=data.get("model"),
            effort=data.get("effort"),
            enable_memory=data.get("enable_memory"),
            enable_history=data.get("enable_history"),
            enable_task_setup_tools=data.get("enable_task_setup_tools"),
            enable_feedback=data.get("enable_feedback"),
            enable_self_improvement=data.get("enable_self_improvement"),
            # Older servers omit it entirely; absent means the platform prompt.
            prompt_profile=data.get("prompt_profile") or "platform",
            disabled_builtin_tools=data.get("disabled_builtin_tools") or [],
            display_order=data.get("display_order"),
            group_id=data.get("group_id"),
            group_name=data.get("group_name"),
            last_active_at=data.get("last_active_at"),
            active_run_count=data.get("active_run_count", 0),
            active_run_id=data.get("active_run_id"),
            status=data.get("status", "enabled"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
        )


@dataclass
class GroupPathItem:
    """One visible ancestor in a Mate Group's root-to-parent path."""

    id: int
    name: str

    @classmethod
    def from_dict(cls, data: dict) -> GroupPathItem:
        return cls(id=data["id"], name=data["name"])


@dataclass
class Group:
    """A recursive Team folder for organizing and sharing Mates."""

    id: int
    name: str
    visibility: str
    created_at: str
    display_order: int | None = None
    user_id: str | None = None
    updated_at: str | None = None
    parent_id: int | None = None
    path: list[GroupPathItem] = field(default_factory=list)
    can_manage: bool = False
    can_leave: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> Group:
        return cls(
            id=data["id"],
            name=data["name"],
            display_order=data.get("display_order"),
            user_id=data.get("user_id"),
            visibility=data.get("visibility", "personal"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
            parent_id=data.get("parent_id"),
            path=[GroupPathItem.from_dict(part) for part in data.get("path") or []],
            can_manage=bool(data.get("can_manage", False)),
            can_leave=bool(data.get("can_leave", False)),
        )


@dataclass
class GroupMember:
    """A person's direct or inherited role across a Team subtree."""

    member_id: int
    name: str
    email: str
    role: Literal["viewer", "runner", "editor"]
    inherited: bool
    inherited_from_group_id: int | None
    inherited_from_group_name: str | None
    can_remove: bool

    @classmethod
    def from_dict(cls, data: dict) -> GroupMember:
        return cls(
            member_id=data["member_id"],
            name=data["name"],
            email=data["email"],
            # A pre-role server can only have viewer-equivalent grants.
            role=data.get("role", "viewer"),
            inherited=bool(data["inherited"]),
            inherited_from_group_id=data.get("inherited_from_group_id"),
            inherited_from_group_name=data.get("inherited_from_group_name"),
            can_remove=bool(data["can_remove"]),
        )


@dataclass
class GroupInvite:
    """An invitation granting a role across a Team subtree."""

    id: int
    email: str
    role: Literal["viewer", "runner", "editor"]
    status: str
    created_at: str
    expires_at: str
    email_sent: bool | None

    @classmethod
    def from_dict(cls, data: dict) -> GroupInvite:
        return cls(
            id=data["id"],
            email=data["email"],
            # Invitations from before role support granted viewer access.
            role=data.get("role", "viewer"),
            status=data["status"],
            created_at=data["created_at"],
            expires_at=data["expires_at"],
            email_sent=data.get("email_sent"),
        )


@dataclass
class GroupInvitePreview:
    """Authenticated preview of the role granted by a Team invite token."""

    group_name: str
    inviter_name: str
    email: str
    valid: bool
    matches_current_user: bool
    requires_verification: bool
    role: Literal["viewer", "runner", "editor"]

    @classmethod
    def from_dict(cls, data: dict) -> GroupInvitePreview:
        return cls(
            group_name=data["group_name"],
            inviter_name=data["inviter_name"],
            email=data["email"],
            valid=bool(data["valid"]),
            matches_current_user=bool(data["matches_current_user"]),
            requires_verification=bool(data["requires_verification"]),
            role=data.get("role", "viewer"),
        )


@dataclass
class GroupShareSkipped:
    """One mate skipped during ``groups.share``."""

    agent_id: int
    reason: str

    @classmethod
    def from_dict(cls, data: dict) -> GroupShareSkipped:
        return cls(agent_id=data["agent_id"], reason=data["reason"])


@dataclass
class GroupShareResult:
    """Result of bulk-setting mate visibility for a group's current members."""

    visibility: str
    updated: list[int]
    skipped: list[GroupShareSkipped]

    @classmethod
    def from_dict(cls, data: dict) -> GroupShareResult:
        return cls(
            visibility=data["visibility"],
            updated=list(data.get("updated") or []),
            skipped=[GroupShareSkipped.from_dict(row) for row in data.get("skipped") or []],
        )


@dataclass
class Bridge:
    """A BlueBubbles bridge (Apple Messages connection).

    Two kinds: ``hosted`` (m8tes-hosted shared server — one-click ``provision()``; creds are
    platform-managed) and ``self_hosted`` (you run your own BlueBubbles server). For hosted
    bridges, ``m8tes_handle`` is the number your team texts and ``link_code`` is the code each
    member texts once to link their phone. The password is write-only (never returned);
    ``webhook_secret`` is populated ONLY on self-hosted create / rotate_secret (shown once).
    """

    id: int
    name: str
    server_url: str
    status: str
    created_at: str
    kind: str = "self_hosted"
    owner_handle: str | None = None
    last_seen_at: str | None = None
    last_outbound_ok_at: str | None = None
    # Hosted bridges: the m8tes number/email your team texts + the active link code.
    m8tes_handle: str | None = None
    link_code: str | None = None
    link_code_expires_at: str | None = None
    # Hosted bridges: True when the active code links exactly one phone, then is consumed.
    link_code_single_use: bool = False
    # Managed (blooio) bridges: the dedicated iMessage number connected to this account.
    provider_number: str | None = None
    webhook_secret: str | None = None
    # Connection health-check result — populated only on self-hosted create.
    connection_ok: bool | None = None
    connection_error: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Bridge:
        return cls(
            id=data["id"],
            name=data["name"],
            server_url=data["server_url"],
            status=data.get("status", "active"),
            created_at=data.get("created_at", ""),
            kind=data.get("kind", "self_hosted"),
            owner_handle=data.get("owner_handle"),
            last_seen_at=data.get("last_seen_at"),
            last_outbound_ok_at=data.get("last_outbound_ok_at"),
            m8tes_handle=data.get("m8tes_handle"),
            link_code=data.get("link_code"),
            link_code_expires_at=data.get("link_code_expires_at"),
            link_code_single_use=bool(data.get("link_code_single_use", False)),
            provider_number=data.get("provider_number"),
            webhook_secret=data.get("webhook_secret"),
            connection_ok=data.get("connection_ok"),
            connection_error=data.get("connection_error"),
        )


@dataclass
class Channel:
    """An inbound channel for this account (Slack or GitHub).

    ``branded`` is true when the account has stored its own app credentials.
    Slack: ``events_url`` / ``actions_url``. GitHub: ``webhook_url``.
    Secrets are never returned.
    """

    channel: str
    branded: bool
    events_url: str | None = None
    actions_url: str | None = None
    webhook_url: str | None = None
    identity_id: str | None = None
    client_id: str | None = None
    github_app_id: str | None = None
    github_app_slug: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Channel:
        return cls(
            channel=data["channel"],
            branded=data["branded"],
            events_url=data.get("events_url"),
            actions_url=data.get("actions_url"),
            webhook_url=data.get("webhook_url"),
            identity_id=data.get("identity_id"),
            client_id=data.get("client_id"),
            github_app_id=data.get("github_app_id"),
            github_app_slug=data.get("github_app_slug"),
        )


@dataclass
class SlackInstallLink:
    authorization_url: str

    @classmethod
    def from_dict(cls, data: dict) -> SlackInstallLink:
        return cls(authorization_url=data["authorization_url"])


@dataclass
class GitHubInstallLink:
    install_url: str

    @classmethod
    def from_dict(cls, data: dict) -> GitHubInstallLink:
        return cls(install_url=data["install_url"])


@dataclass
class ChannelInstallLinks:
    """Returned by ``client.channels.install_links`` — Slack, plus GitHub when configured."""

    slack: SlackInstallLink
    github: GitHubInstallLink | None = None

    @classmethod
    def from_dict(cls, data: dict) -> ChannelInstallLinks:
        github = data.get("github")
        return cls(
            slack=SlackInstallLink.from_dict(data["slack"]),
            github=GitHubInstallLink.from_dict(github) if github else None,
        )


@dataclass
class HandleLink:
    """A verified iMessage handle (phone/email) linked to a hosted bridge's account."""

    id: int
    handle: str
    verified_at: str
    label: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> HandleLink:
        return cls(
            id=data["id"],
            handle=data["handle"],
            verified_at=data.get("verified_at", ""),
            label=data.get("label"),
        )


@dataclass
class RunUsage:
    """Token counts + USD cost for one run. `cost_usd` is a Decimal string and
    matches what billing meters (SDK-authoritative cost with calculated fallback)."""

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    total_tokens: int
    cost_usd: str

    @classmethod
    def from_dict(cls, data: dict) -> RunUsage:
        return cls(
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cache_read_tokens=data.get("cache_read_tokens", 0),
            cache_creation_tokens=data.get("cache_creation_tokens", 0),
            total_tokens=data.get("total_tokens", 0),
            cost_usd=data.get("cost_usd", "0"),
        )


@dataclass
class RunStartedBy:
    """The agent run that started a run: an agent handed work over from inside one of its
    own runs (create_task with run_immediately, or start_task_run). The run's first
    message is the brief that agent wrote, not something a person typed."""

    run_id: int
    teammate_id: int
    # The agent's current name. None when the agent no longer exists.
    teammate_name: str | None = None
    # That agent's template (company-agent for the Lead Mate). None for a custom
    # agent, when the agent no longer exists, or when it is outside the run's account.
    teammate_template_slug: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> RunStartedBy:
        return cls(
            run_id=data["run_id"],
            teammate_id=data["teammate_id"],
            teammate_name=data.get("teammate_name"),
            teammate_template_slug=data.get("teammate_template_slug"),
        )


@dataclass
class Run:
    """A run (execution) of an agent."""

    id: int
    teammate_id: int | None
    status: str
    output: str | None
    error: str | None
    user_id: str | None
    metadata: dict | None
    created_at: str
    updated_at: str | None
    permission_mode: str | None = None
    email_address: str | None = None
    # The task this run executed (every run belongs to exactly one task; ad-hoc runs
    # get an auto-created one). Pull a task's run history: client.runs.list(task_id=...)
    task_id: int | None = None
    # Failure / retry metadata. A retry creates a NEW run; `retry_of_run_id` links
    # it to the one it retried. `retryable` says whether runs.retry() will be
    # accepted; `error_code` is the machine-readable failure class when known.
    error_code: str | None = None
    # Coarse bucket for a classified stop: "limit" when a quota, rate limit or spend
    # ceiling stopped it (the provider's or the plan's), "error" for everything else.
    # Set when status is "failed", and also when status is "cancelled" but a mid-run
    # spend guard retained a classified reason (cancelled:{source};prior={reason}).
    # None for a plain human stop and for runs that did not fail. Derived server-side
    # from the same classification `error_code` reports, so a client can soften a limit
    # in its own UI without matching on provider prose — which providers reword whenever
    # they like. Presentation only, not a separate run state.
    failure_kind: str | None = None
    retryable: bool = False
    # A saved conversation can resume on the same failed/cancelled run via reply().
    can_continue: bool = False
    # Which credential paid for the run: "oauth_subscription" = the account's own
    # Claude Pro/Max subscription (prepaid balance untouched); "gateway_virtual_key"
    # / "api_key" = billed to the prepaid balance or plan. None until routed.
    auth_method: str | None = None
    auth_provider: str | None = None
    retry_of_run_id: int | None = None
    retry_count: int = 0
    # Automatic recovery: attempts used and when recovery is due (ISO timestamp).
    # Interrupted task sessions, including scheduled work, resume this same run;
    # other scheduled transient failures may create a retry child. None = not queued.
    auto_retry_count: int = 0
    # None means an older server; fall back to auto_retry_count when displaying a budget.
    auto_recovery_attempt_count: int | None = None
    next_retry_at: str | None = None
    # Set when this run's work was started again as a new run: that run's id, and
    # when it started. None while an automatic retry is only queued, and none when
    # nothing has retried this run. The child still points back via retry_of_run_id.
    retried_by_run_id: int | None = None
    retried_at: str | None = None
    # Structured result matching the `output_schema` the run was created with. None when no schema
    # was requested — and also None when the model produced no structured result (a run cut short
    # by truncation, a pause, or a spend limit still completes, with its text `output` intact).
    # Always None-check before indexing.
    output_data: dict | None = None
    # Token counts + USD cost for this run; None until metrics arrive.
    usage: RunUsage | None = None
    # Operational fields (2026-08-02): what the run was called, how it was triggered,
    # whether it is shared or archived, and where its sandbox got to. Pinned against
    # DevRunResponse by tests/unit/test_v2_schema_contract.py.
    task_name: str | None = None
    trigger_source: str | None = None
    # Set when an agent started this run from inside one of its own runs: that run and
    # its agent. None when a person, a schedule or an event started it.
    started_by: RunStartedBy | None = None
    # The model and reasoning effort this run is on. A run keeps both for every follow-up,
    # resume and retry; None until its first turn, and while a provider switch sets them aside.
    model: str | None = None
    effort: str | None = None
    # Seconds a turn's saved conversation (its prompt cache) stays warm: 300 or 3600.
    prompt_cache_ttl_seconds: int | None = None
    run_mode: str | None = None
    archived: bool = False
    share_token: str | None = None
    sandbox_state: str | None = None
    description: str | None = None
    retention_mode: str | None = None
    started_at: str | None = None
    # When this turn started. A reply on the same run resets it; created_at does not.
    turn_started_at: str | None = None
    last_activity_at: str | None = None
    # The server's own verdict on the run (2026-08-03). `stop_reason` distinguishes a
    # refused or truncated run from a clean one — without it a UI renders both the same.
    # `retry_blocked_reason` is why runs.retry() would be refused, so a client can say so
    # instead of offering a call that will fail; `retryable` is the same fact as a boolean.
    stop_reason: str | None = None
    is_expired: bool = False
    retry_blocked_reason: str | None = None
    retry_blocked_message: str | None = None
    # When this run's result was delivered out-of-band (a scheduled run emails its
    # summary). Pairs with `last_viewed_at`: together they answer "has the owner caught
    # up?", and either alone answers it wrong — an emailed run that was never opened
    # in-app is read, not unread.
    notified_at: str | None = None
    # Where that delivery went: "email" or "slack". None when nothing was sent (a
    # scheduled all-clear stamps `notified_at` alone), so "Emailed" is never a guess.
    notified_channel: str | None = None
    # Did this run already take an action? Only `get()` computes the whole-run verdict.
    repeats_actions: bool | None = None
    # Would the offered recovery repeat an action? Chat covers only the latest user
    # turn; task retry covers the full run. None means "not computed", not "safe".
    recovery_repeats_actions: bool | None = None
    last_viewed_at: str | None = None
    # Which meter the run settles on: "api" (prepaid balance — end-user-scoped /
    # embedding work) or "platform" (subscription plan — first-party work, INCLUDING
    # the account's own API-key calls). Stamped at creation.
    billing_surface: str = "platform"
    # Where the run came in: "api", "app", "cli", "email", "slack", "imessage",
    # "webhook". Attribution only, never billing — a first-party API-key call is
    # channel "api" but billing_surface "platform", so the two answer different
    # questions and filtering a developer view on surface alone hides your own traffic.
    channel: str | None = None
    # Short board/list card excerpt of the closing message (HEADLINE preferred,
    # else marker-stripped latest prose). Null when there is nothing scannable —
    # NO-REPLY opt-outs and mid-run narration without a stamped closing included.
    closing_preview: str | None = None
    latest_message_preview: str | None = None
    # Completion-time output files (name + size) when the server stamped a
    # manifest. None = unknown (call runs.files()); [] = run produced no files.
    # Bytes still come from runs.download_file / the download endpoint.
    files: list[RunFile] | None = None
    needs_reply: bool = False
    # This caller marked the run or one of its messages (private to the caller).
    # Other people do not see the mark; it stays until this caller clears it.
    # A reply, view, or archive does not clear it.
    needs_me: bool = False
    # This caller marked the run itself, not only one of its messages. needs_me is
    # true when this is true or needs_me_message_ids is not empty.
    needs_me_run: bool = False
    # Message ids this caller marked, oldest in the transcript first. Empty when
    # only the run is marked, or when nothing is marked.
    needs_me_message_ids: list[int] | None = None
    # Populated on runs.reply() and on GET while an inbound message is still
    # pending/dispatching: "resumed" — the message became the run's next turn
    # immediately; "queued" — parked for delivery as the next turn. None when
    # nothing is queued.
    delivery: str | None = None
    # The FIFO-head inbound message id when delivery == "queued".
    queued_message_id: int | None = None
    # Every undelivered inbound message id for this run (pending + dispatching).
    # Wait helpers match await_queued_message_id against this list.
    pending_queued_message_ids: list[int] | None = None
    # Cancelled before delivery — wait must not return the prior turn as the result.
    cancelled_queued_message_ids: list[int] | None = None

    @property
    def agent_id(self) -> int | None:
        """Canonical alias for the wire field teammate_id."""
        return self.teammate_id

    @classmethod
    def from_dict(cls, data: dict) -> Run:
        return cls(
            id=data["id"],
            teammate_id=data.get("teammate_id"),
            status=data.get("status", "running"),
            output=data.get("output"),
            error=data.get("error"),
            user_id=data.get("user_id"),
            metadata=data.get("metadata"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
            permission_mode=data.get("permission_mode"),
            email_address=data.get("email_address"),
            task_id=data.get("task_id"),
            error_code=data.get("error_code"),
            failure_kind=data.get("failure_kind"),
            auth_method=data.get("auth_method"),
            auth_provider=data.get("auth_provider"),
            retryable=data.get("retryable", False),
            can_continue=data.get("can_continue", False),
            retry_of_run_id=data.get("retry_of_run_id"),
            retry_count=data.get("retry_count", 0),
            auto_retry_count=data.get("auto_retry_count", 0),
            auto_recovery_attempt_count=data.get("auto_recovery_attempt_count"),
            next_retry_at=data.get("next_retry_at"),
            retried_by_run_id=data.get("retried_by_run_id"),
            retried_at=data.get("retried_at"),
            output_data=data.get("output_data"),
            usage=RunUsage.from_dict(data["usage"]) if data.get("usage") else None,
            task_name=data.get("task_name"),
            trigger_source=data.get("trigger_source"),
            started_by=(
                RunStartedBy.from_dict(data["started_by"]) if data.get("started_by") else None
            ),
            channel=data.get("channel"),
            billing_surface=data.get("billing_surface") or "platform",
            model=data.get("model"),
            effort=data.get("effort"),
            prompt_cache_ttl_seconds=data.get("prompt_cache_ttl_seconds"),
            run_mode=data.get("run_mode"),
            archived=bool(data.get("archived", False)),
            share_token=data.get("share_token"),
            sandbox_state=data.get("sandbox_state"),
            description=data.get("description"),
            retention_mode=data.get("retention_mode"),
            started_at=data.get("started_at"),
            turn_started_at=data.get("turn_started_at"),
            last_activity_at=data.get("last_activity_at"),
            stop_reason=data.get("stop_reason"),
            is_expired=data.get("is_expired", False),
            retry_blocked_reason=data.get("retry_blocked_reason"),
            retry_blocked_message=data.get("retry_blocked_message"),
            notified_at=data.get("notified_at"),
            notified_channel=data.get("notified_channel"),
            repeats_actions=data.get("repeats_actions"),
            recovery_repeats_actions=data.get("recovery_repeats_actions"),
            last_viewed_at=data.get("last_viewed_at"),
            closing_preview=data.get("closing_preview"),
            latest_message_preview=data.get("latest_message_preview"),
            files=(
                None if data.get("files") is None else [RunFile.from_dict(f) for f in data["files"]]
            ),
            needs_reply=data.get("needs_reply", False),
            needs_me=data.get("needs_me", False),
            needs_me_run=data.get("needs_me_run", False),
            needs_me_message_ids=data.get("needs_me_message_ids") or [],
            delivery=data.get("delivery"),
            queued_message_id=data.get("queued_message_id"),
            pending_queued_message_ids=data.get("pending_queued_message_ids") or [],
            cancelled_queued_message_ids=data.get("cancelled_queued_message_ids") or [],
        )


@dataclass
class Task:
    """A reusable task definition attached to an agent."""

    id: int
    teammate_id: int
    name: str | None
    instructions: str
    tools: list[str]
    expected_output: str | None
    goals: str | None
    user_id: str | None
    status: str
    created_at: str
    updated_at: str | None = None
    app_trigger_count: int = 0
    # Added 2026-08-02 — provenance + approval behaviour, matching DevTaskResponse.
    permission_mode: str | None = None
    source: str | None = None
    # Board position and the onboarding flag. Published because the console reads a
    # task THROUGH v2 — a field withheld here simply arrives as None.
    workflow_stage: str | None = None
    is_bootstrap: bool = False
    email_notifications: bool = True
    webhook_url: str | None = None
    webhook_enabled: bool = False
    # Template propagation metadata (null on custom tasks). Set when a task
    # was seeded from an agent template — see /api/v2/teammate-templates
    # and Teammates.create(from_template=...).
    source_template_task_slug: str | None = None
    is_modified: bool = False
    user_recommends_removal: bool = False
    # Built-in tool defaults; None = inherit from the agent (then platform default).
    enable_memory: bool | None = None
    enable_history: bool | None = None
    enable_task_setup_tools: bool | None = None
    enable_feedback: bool | None = None
    # Self-improvement lessons toggle (task-level, non-null; default on).
    enable_lessons: bool = True
    # What an event does while an earlier event's run is working or just ended: "join_live_run"
    # (queued on that run as its next message, the default for a new task) or "new_run" (one
    # run per event).
    event_overlap: str = "new_run"
    # Per-task overrides. None = inherit the agent's (then the platform default).
    model: str | None = None
    effort: str | None = None

    @property
    def agent_id(self) -> int | None:
        """Canonical alias for the wire field teammate_id."""
        return self.teammate_id

    @classmethod
    def from_dict(cls, data: dict) -> Task:
        return cls(
            id=data["id"],
            teammate_id=data["teammate_id"],
            name=data.get("name"),
            instructions=data["instructions"],
            tools=data.get("tools", []),
            expected_output=data.get("expected_output"),
            goals=data.get("goals"),
            user_id=data.get("user_id"),
            status=data.get("status", "enabled"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
            app_trigger_count=data.get("app_trigger_count", 0),
            permission_mode=data.get("permission_mode"),
            source=data.get("source"),
            workflow_stage=data.get("workflow_stage"),
            is_bootstrap=bool(data.get("is_bootstrap", False)),
            email_notifications=data.get("email_notifications", True),
            webhook_url=data.get("webhook_url"),
            webhook_enabled=data.get("webhook_enabled", False),
            source_template_task_slug=data.get("source_template_task_slug"),
            is_modified=data.get("is_modified", False),
            user_recommends_removal=data.get("user_recommends_removal", False),
            enable_memory=data.get("enable_memory"),
            enable_history=data.get("enable_history"),
            enable_task_setup_tools=data.get("enable_task_setup_tools"),
            enable_feedback=data.get("enable_feedback"),
            enable_lessons=data.get("enable_lessons", True),
            event_overlap=data.get("event_overlap", "new_run"),
            model=data.get("model"),
            effort=data.get("effort"),
        )


@dataclass
class TriggerLastRun:
    """The newest run a schedule started, in the fields that say how it went.

    A retry counts: it is the newest attempt. Read it with ``failure_kind`` and
    ``next_retry_at`` to tell a run that failed from one waiting for a plan to reopen."""

    run_id: int
    status: str
    created_at: str
    updated_at: str | None = None
    #: Machine-readable failure classification, when known.
    error_code: str | None = None
    #: ``limit`` when a quota, rate limit or spend ceiling stopped the run, ``error`` for
    #: everything else that failed. Same meaning as on the run itself.
    failure_kind: str | None = None
    #: When the platform will start this run again, when it has queued that.
    next_retry_at: str | None = None
    #: Automatic restarts used so far.
    auto_retry_count: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> TriggerLastRun:
        return cls(
            run_id=data["run_id"],
            status=data["status"],
            created_at=data["created_at"],
            updated_at=data.get("updated_at"),
            error_code=data.get("error_code"),
            failure_kind=data.get("failure_kind"),
            next_retry_at=data.get("next_retry_at"),
            auto_retry_count=data.get("auto_retry_count", 0),
        )


@dataclass
class Trigger:
    """A trigger (schedule, webhook, email, or app) attached to a task."""

    #: Unique across every trigger on the task: ``schedule_5`` / ``app_5`` for the
    #: row-backed ones, ``webhook`` / ``email`` for the singletons. A string because
    #: schedules and app triggers are separate id sequences — as bare ints, one number
    #: named two different triggers.
    id: str
    type: str
    enabled: bool
    task_id: int | None = None
    task_name: str | None = None
    cron: str | None = None
    interval_seconds: int | None = None
    #: ISO 8601 fire time of a ONE-TIME schedule; None for recurring triggers. This, not
    #: ``next_run``, is what says when a one-shot runs: ``next_run`` is read from the live
    #: scheduler job and is absent whenever the API process is not the scheduler leader.
    run_at: str | None = None
    timezone: str = "UTC"
    next_run: str | None = None
    #: Schedules only. Why the SYSTEM stopped this schedule: ``funding_required`` (no usable
    #: plan or paid balance), ``model_connection_required`` (no model provider connected)
    #: or ``inactive_account`` (a free account away for 30 days). None while it runs and
    #: when a person paused it.
    pause_reason: str | None = None
    #: Schedules only, and only when listed with ``include_last_run=True``: the newest run
    #: this schedule started in the last 14 days. None otherwise.
    last_run: TriggerLastRun | None = None
    #: Schedules only, and only with ``include_last_run=True``: how many scheduled
    #: occurrences failed in a row, newest first (last 14 days, at most 60 runs). 0 when
    #: the newest finished occurrence delivered. None when not asked for.
    failure_streak: int | None = None
    #: Schedules only, and only with ``include_last_run=True``: the first time this
    #: schedule was due, after its newest run (or after it was last switched on or edited),
    #: that is more than an hour past with no run. ISO 8601. A missed occurrence leaves no
    #: run behind, so this is where it shows. None when every due time produced a run, for
    #: paused, one-time and interval schedules, and when not asked for.
    missed_occurrence_at: str | None = None
    url: str | None = None
    address: str | None = None
    # App trigger fields (Composio)
    app: str | None = None
    trigger_name: str | None = None
    trigger_config: dict | None = None

    @property
    def pagination_cursor(self) -> str | None:
        """Account-list cursor; nested task triggers have no task_id and do not page."""
        return f"{self.task_id}:{self.id}" if self.task_id is not None else None

    @classmethod
    def from_dict(cls, data: dict) -> Trigger:
        return cls(
            id=data["id"],
            type=data["type"],
            enabled=data.get("enabled", True),
            task_id=data.get("task_id"),
            task_name=data.get("task_name"),
            cron=data.get("cron"),
            interval_seconds=data.get("interval_seconds"),
            run_at=data.get("run_at"),
            timezone=data.get("timezone", "UTC"),
            next_run=data.get("next_run"),
            pause_reason=data.get("pause_reason"),
            last_run=TriggerLastRun.from_dict(data["last_run"]) if data.get("last_run") else None,
            failure_streak=data.get("failure_streak"),
            missed_occurrence_at=data.get("missed_occurrence_at"),
            url=data.get("url"),
            address=data.get("address"),
            app=data.get("app"),
            trigger_name=data.get("trigger_name"),
            trigger_config=data.get("trigger_config"),
        )


@dataclass
class AppTool:
    """A tool an app exposes, with separate side-effect and approval verdicts."""

    slug: str
    name: str
    description: str | None = None
    read_only: bool = False
    approval_mode: Literal["never", "depends_on_input", "always"] = "always"

    @classmethod
    def from_dict(cls, data: dict) -> AppTool:
        return cls(
            slug=data["slug"],
            name=data["name"],
            description=data.get("description"),
            read_only=bool(data.get("read_only", False)),
            approval_mode=data.get("approval_mode", "always"),
        )


@dataclass
class AppTriggerType:
    """Available trigger type for an app (Composio discovery)."""

    slug: str
    name: str
    description: str | None = None
    config: dict = field(default_factory=dict)
    payload: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> AppTriggerType:
        return cls(
            slug=data["slug"],
            name=data["name"],
            description=data.get("description"),
            config=data.get("config", {}),
            payload=data.get("payload", {}),
        )


@dataclass
class TeammateDocument:
    """An agent's persistent document (e.g. latest-report).

    `content` is None on list responses — fetch one document to get its text.
    """

    id: int
    name: str
    summary: str
    mime_type: str
    size_bytes: int
    source: str
    source_run_id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None
    content: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> TeammateDocument:
        return cls(
            id=data["id"],
            name=data["name"],
            summary=data.get("summary", ""),
            mime_type=data.get("mime_type", "text/markdown"),
            size_bytes=data.get("size_bytes", 0),
            source=data.get("source", ""),
            source_run_id=data.get("source_run_id"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
            content=data.get("content"),
        )


@dataclass
class RepoSafety:
    safe_to_run: bool
    problems: list[str]

    @classmethod
    def from_dict(cls, data: dict) -> RepoSafety:
        return cls(safe_to_run=bool(data["safe_to_run"]), problems=list(data.get("problems") or []))


@dataclass
class AgentRepo:
    """A repository bound to an agent for coding runs."""

    id: int
    repo_full_name: str
    repo_id: int
    default_branch: str
    mode: str
    commands_approved: bool
    commands_digest: str
    setup_command: str | None = None
    test_command: str | None = None
    lint_command: str | None = None
    safety: RepoSafety | None = None

    @classmethod
    def from_dict(cls, data: dict) -> AgentRepo:
        safety = data.get("safety")
        return cls(
            id=data["id"],
            repo_full_name=data["repo_full_name"],
            repo_id=data["repo_id"],
            default_branch=data["default_branch"],
            mode=data["mode"],
            commands_approved=bool(data["commands_approved"]),
            commands_digest=data["commands_digest"],
            setup_command=data.get("setup_command"),
            test_command=data.get("test_command"),
            lint_command=data.get("lint_command"),
            safety=RepoSafety.from_dict(safety) if safety else None,
        )


@dataclass
class AgentRepoEnvKey:
    """One stored secret's name and when it was last set. The value is write-only."""

    key: str
    updated_at: str

    @classmethod
    def from_dict(cls, data: dict) -> AgentRepoEnvKey:
        return cls(key=data["key"], updated_at=data.get("updated_at", ""))


@dataclass
class AgentRepoEnv:
    """The secrets a coding run on one repo may read — names only, never values."""

    repo_id: int
    keys: list[AgentRepoEnvKey] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> AgentRepoEnv:
        return cls(
            repo_id=data["repo_id"],
            keys=[AgentRepoEnvKey.from_dict(k) for k in data.get("keys") or []],
        )


@dataclass
class GitHubAppStatus:
    """Account GitHub App connection state."""

    state: str
    repo_count: int
    account_login: str | None = None
    install_allowed: bool = True
    branded: bool = False
    app_slug: str | None = None
    setup_pending: bool = False
    # Pass back as setup_url(cancel_epoch=…) so Use m8tes App races refuse cleanly.
    manifest_epoch: int = 0
    # Login the connected install answers to, or None when there is nothing to teach.
    # Not app_slug: an own App can exist while the install a comment hits is still
    # the platform App.
    mention_handle: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> GitHubAppStatus:
        return cls(
            state=data["state"],
            repo_count=int(data["repo_count"]),
            account_login=data.get("account_login"),
            install_allowed=bool(data.get("install_allowed", True)),
            branded=bool(data.get("branded", False)),
            app_slug=data.get("app_slug"),
            setup_pending=bool(data.get("setup_pending", False)),
            manifest_epoch=int(data.get("manifest_epoch", 0) or 0),
            mention_handle=data.get("mention_handle"),
        )


@dataclass
class GitHubRepository:
    id: int
    full_name: str
    default_branch: str
    private: bool

    @classmethod
    def from_dict(cls, data: dict) -> GitHubRepository:
        return cls(
            id=data["id"],
            full_name=data["full_name"],
            default_branch=data["default_branch"],
            private=bool(data["private"]),
        )


@dataclass
class RunOutcome:
    """Condensed result of a run — the outcome, not the transcript.

    `summary` is the agent's closing message (None when the run ended on a tool
    call); `cost_usd` is the run's metered cost as a decimal string (None until
    cost is recorded); `needs_reply` flags a closing message that asks for a
    decision — reply via runs.reply(). `delivery_channel` is how the agent chose
    to deliver the outcome (email, slack, or none) via set_run_delivery.
    """

    run_id: int
    status: str
    summary: str | None
    headline: str | None
    needs_reply: bool
    needs_reply_count: int | None
    delivery_channel: str
    output_data: dict | None
    message_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: str | None

    @classmethod
    def from_dict(cls, data: dict) -> RunOutcome:
        return cls(
            run_id=data["run_id"],
            status=data.get("status", "running"),
            summary=data.get("summary"),
            headline=data.get("headline"),
            needs_reply=data.get("needs_reply", False),
            needs_reply_count=data.get("needs_reply_count"),
            delivery_channel=data.get("delivery_channel", "email"),
            output_data=data.get("output_data"),
            message_count=data.get("message_count", 0),
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            total_tokens=data.get("total_tokens", 0),
            cost_usd=data.get("cost_usd"),
        )


@dataclass
class RunShare:
    """A run's public read-only share link (POST /runs/{id}/share)."""

    share_token: str
    share_url: str

    @classmethod
    def from_dict(cls, data: dict) -> RunShare:
        return cls(share_token=data["share_token"], share_url=data["share_url"])


@dataclass
class RunActivity:
    """Minimal run status; includes completed turns still waiting on a reply."""

    id: int
    status: str
    created_at: str
    task_id: int | None = None
    last_activity_at: str | None = None
    error_code: str | None = None
    next_retry_at: str | None = None
    auto_retry_count: int = 0
    auto_recovery_attempt_count: int | None = None
    cancelled_at: str | None = None
    needs_reply: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> RunActivity:
        return cls(**{name: data[name] for name in cls.__dataclass_fields__ if name in data})


@dataclass
class AgentRunActivity:
    """Every active or human-blocked run plus the latest settled run for one visible agent."""

    agent_id: int
    runs: list[RunActivity]

    @classmethod
    def from_dict(cls, data: dict) -> AgentRunActivity:
        return cls(
            agent_id=data["agent_id"], runs=[RunActivity.from_dict(run) for run in data["runs"]]
        )


@dataclass
class RunActivitySnapshot:
    """Complete unpaginated activity snapshot, not a completion event feed."""

    data: list[AgentRunActivity]

    @classmethod
    def from_dict(cls, data: dict) -> RunActivitySnapshot:
        return cls(data=[AgentRunActivity.from_dict(group) for group in data["data"]])


@dataclass
class RunCheck:
    """Aggregate run counters for cheap change detection (GET /runs/check).

    Deliberately tiny — counts only, never rows — so it can be polled on a short
    interval without the cost of re-listing. Compare all the fields: any change
    means something happened (a run created, archived, finished, or started
    waiting on a human; a Mate or Team created, renamed, or archived).

    The roster and Teams fields are tracked apart from the run counters because
    they move independently — an agent renaming a Mate touches neither
    `total_count` nor `latest_change_at`. Without them a client that renders runs
    grouped by Mate has to re-list the whole roster on every poll to stay correct.

    Every field is scoped exactly like the list it probes, so it never reports on
    rows the caller could not read directly.
    """

    total_count: int
    latest_run_id: int | None
    awaiting_count: int
    latest_change_at: str | None
    roster_count: int = 0
    roster_change_at: str | None = None
    teams_count: int = 0
    teams_change_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> RunCheck:
        return cls(
            total_count=data["total_count"],
            latest_run_id=data.get("latest_run_id"),
            awaiting_count=data.get("awaiting_count", 0),
            latest_change_at=data.get("latest_change_at"),
            roster_count=data.get("roster_count", 0),
            roster_change_at=data.get("roster_change_at"),
            teams_count=data.get("teams_count", 0),
            teams_change_at=data.get("teams_change_at"),
        )


@dataclass
class ContinueStoppedSkipped:
    """A run that ``continue_stopped`` left alone.

    ``reason`` is a stable string: ``"not_found"``, ``"not_stopped_by_a_limit"``,
    ``"cannot_continue"``, ``"archived"`` or ``"already_running"``.
    """

    run_id: int
    reason: str

    @classmethod
    def from_dict(cls, data: dict) -> ContinueStoppedSkipped:
        return cls(run_id=data["run_id"], reason=data["reason"])


@dataclass
class ContinueStoppedRuns:
    """What one ``runs.continue_stopped()`` call did (POST /runs/continue-stopped).

    Every run lands in exactly one list. ``started`` runs are running again with a fresh
    automatic-retry budget. ``waiting`` runs were left exactly as they were: their queued
    automatic start, their tries and their reset time are untouched. ``skipped`` holds the
    runs the call left alone, each with a stable ``reason``. With ``run_ids`` that is every
    named run that cannot be continued. Without them it is only a run a limit had stopped when
    the call began and that was not started: its start was refused, or it changed while the call
    worked (archived, stopped, or started by someone else). A run no limit stopped is not part
    of "every stopped run" and is not listed.

    ``next_plan_opens_at`` is set only when plans are connected and every one is closed: the
    earliest time one reopens. Nothing was started then.
    """

    started: list[int]
    waiting: list[int]
    skipped: list[ContinueStoppedSkipped]
    plans_connected: int
    plans_open: int
    next_plan_opens_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> ContinueStoppedRuns:
        return cls(
            started=list(data.get("started", [])),
            waiting=list(data.get("waiting", [])),
            skipped=[ContinueStoppedSkipped.from_dict(s) for s in data.get("skipped", [])],
            plans_connected=data.get("plans_connected", 0),
            plans_open=data.get("plans_open", 0),
            next_plan_opens_at=data.get("next_plan_opens_at"),
        )


@dataclass
class RunFile:
    """A file generated by a run."""

    name: str
    size: int
    label: str | None = None
    #: "input" when the user attached the file, "output" when the mate made it, None when
    #: the run has no record of its uploads. Listings put outputs first.
    origin: Literal["input", "output"] | None = None
    #: Hash of the stored copy of a finished run's file, None when none is stored. It is the
    #: download's ETag; add `?v=<sha256>` to the download URL to cache it for good.
    sha256: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> RunFile:
        return cls(
            name=data["name"],
            size=data["size"],
            label=data.get("label"),
            origin=data.get("origin"),
            sha256=data.get("sha256"),
        )


@dataclass
class RunMessage:
    """One conversation message on a run (GET /runs/{id}/messages).

    Full transcript for UI reload / reconnect — role, prose content, and optional
    structured content_blocks. Prefer runs.outcome() when you only need the closing
    summary.
    """

    id: int
    run_id: int
    sequence: int
    role: str
    content: str
    content_blocks: list[dict] | None
    event_metadata: dict
    created_at: str
    # Per-turn cost and timing (2026-08-02). The only place spend is attributable to a
    # single turn. Pinned against RunMessageResponse by tests/unit/test_v2_schema_contract.py.
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_creation_tokens: int | None = None
    cache_read_tokens: int | None = None
    claude_cost_usd: str | None = None
    sandbox_cost_usd: str | None = None
    execution_time_ms: int | None = None
    error_message: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> RunMessage:
        return cls(
            id=data["id"],
            run_id=data["run_id"],
            sequence=data["sequence"],
            role=data["role"],
            content=data.get("content", ""),
            content_blocks=data.get("content_blocks"),
            event_metadata=data.get("event_metadata") or {},
            created_at=data.get("created_at", ""),
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
            cache_creation_tokens=data.get("cache_creation_tokens"),
            cache_read_tokens=data.get("cache_read_tokens"),
            claude_cost_usd=data.get("claude_cost_usd"),
            sandbox_cost_usd=data.get("sandbox_cost_usd"),
            execution_time_ms=data.get("execution_time_ms"),
            error_message=data.get("error_message"),
        )


@dataclass
class AuditLog:
    """A single API request audit record."""

    id: int
    method: str
    path: str
    status_code: int
    duration_ms: int
    action: str | None
    resource_type: str | None
    resource_id: str | None
    api_key_prefix: str | None
    created_at: str

    @classmethod
    def from_dict(cls, data: dict) -> AuditLog:
        return cls(
            id=data["id"],
            method=data["method"],
            path=data["path"],
            status_code=data["status_code"],
            duration_ms=data["duration_ms"],
            action=data.get("action"),
            resource_type=data.get("resource_type"),
            resource_id=data.get("resource_id"),
            api_key_prefix=data.get("api_key_prefix"),
            created_at=data.get("created_at", ""),
        )


@dataclass
class TeammateWebhook:
    """Teammate webhook trigger details (returned when enabling webhook)."""

    enabled: bool
    url: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> TeammateWebhook:
        return cls(enabled=data["enabled"], url=data.get("url"))


@dataclass
class EmailInbox:
    """Teammate email inbox status (returned when enabling email inbox)."""

    enabled: bool
    address: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> EmailInbox:
        return cls(enabled=data["enabled"], address=data.get("address"))


@dataclass
class SlackHomeChannel:
    """A teammate's own private Slack channel (returned by create_slack_channel)."""

    team_id: str
    channel_id: str
    created: bool
    name: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> SlackHomeChannel:
        return cls(
            team_id=data["team_id"],
            channel_id=data["channel_id"],
            created=data["created"],
            name=data.get("name"),
        )


@dataclass
class FetchmailInbox:
    """Teammate fetchmail (read-only) inbox status."""

    enabled: bool
    address: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> FetchmailInbox:
        return cls(enabled=data["enabled"], address=data.get("address"))


@dataclass
class App:
    """An available tool/integration."""

    name: str
    display_name: str
    category: str
    connected: bool
    auth_type: str = ""  # "composio" | "api_key" | "api_key_proxy" | "platform_provisioned"
    logo_url: str | None = None

    key: str = ""
    kind: str = ""
    api_key_documentation_url: str | None = None
    api_key_guidance: str | None = None
    api_key_label: str | None = None
    oauth_available: bool = False
    region_options: list[str] | None = None
    use_case_category: str = "general"
    is_popular: bool = False

    @property
    def needs_oauth(self) -> bool:
        """True for OAuth-based integrations (Gmail, Slack, etc.).
        False for API key integrations (Gemini, OpenAI, etc.).

        Use to route to the right helper:
            if app.needs_oauth:
                conn = client.apps.connect_oauth(
                    app.name, redirect_uri=callback_url, user_id=uid
                )
            else:
                conn = client.apps.connect_api_key(app.name, api_key=user_key, user_id=uid)
        """
        return self.auth_type == "composio"

    @classmethod
    def from_dict(cls, data: dict) -> App:
        return cls(
            name=data["name"],
            display_name=data.get("display_name", data["name"]),
            category=data.get("category", "general"),
            connected=data.get("connected", False),
            auth_type=data.get("auth_type", ""),
            logo_url=data.get("logo_url"),
            key=data.get("key", ""),
            kind=data.get("kind", ""),
            api_key_documentation_url=data.get("api_key_documentation_url"),
            api_key_guidance=data.get("api_key_guidance"),
            api_key_label=data.get("api_key_label"),
            oauth_available=data.get("oauth_available", False),
            region_options=data.get("region_options"),
            use_case_category=data.get("use_case_category", "general"),
            is_popular=data.get("is_popular", False),
        )


@dataclass
class BuiltInTool:
    """A platform built-in tool (memory, task history, task setup, feedback, etc.).

    Built-ins are NOT passed in the ``tools=[...]`` array — that's for integrations
    and custom MCP servers. The four ``configurable`` ones (memory, history,
    task_setup_tools, feedback) are toggled via the ``enable_*`` fields on
    agents/tasks/runs. ``multi_tenant_safe=False`` means the tool is skipped on
    end-user (``user_id``-scoped) runs.
    """

    name: str
    server_name: str
    display_name: str
    description: str
    enabled: bool
    multi_tenant_safe: bool
    configurable: bool

    @classmethod
    def from_dict(cls, data: dict) -> BuiltInTool:
        return cls(
            name=data["name"],
            server_name=data.get("server_name", ""),
            display_name=data.get("display_name", data["name"]),
            description=data.get("description", ""),
            enabled=data.get("enabled", False),
            multi_tenant_safe=data.get("multi_tenant_safe", False),
            configurable=data.get("configurable", False),
        )


@dataclass
class AppConnectionDetails:
    """A saved app connection. ``id`` addresses this one account (rename, disconnect)."""

    connection_id: str | None
    status: Literal["active", "expired", "revoked"]
    account_label: str | None
    scopes: list[str]
    updated_at: str

    app_key: str = ""
    provider: str = ""
    kind: str = ""
    account_id: str | None = None
    accessible_customers: list[str] = field(default_factory=list)
    id: int | None = None
    name: str = ""
    label: str | None = None
    notes: str | None = None
    visibility: Literal["personal", "organization"] = "personal"

    @classmethod
    def from_dict(cls, data: dict) -> AppConnectionDetails:
        return cls(
            connection_id=data.get("connection_id"),
            status=data["status"],
            account_label=data.get("account_label"),
            scopes=data.get("scopes", []),
            updated_at=data["updated_at"],
            app_key=data.get("app_key", ""),
            provider=data.get("provider", ""),
            kind=data.get("kind", ""),
            account_id=data.get("account_id"),
            accessible_customers=data.get("accessible_customers", []),
            id=data.get("id"),
            name=data.get("name", ""),
            label=data.get("label"),
            notes=data.get("notes"),
            visibility=data.get("visibility", "personal"),
        )


@dataclass
class AppConnectionInitiation:
    """Returned by apps.connect() — redirect the user to authorization_url to complete OAuth."""

    authorization_url: str
    connection_id: str

    @classmethod
    def from_dict(cls, data: dict) -> AppConnectionInitiation:
        return cls(
            authorization_url=data["authorization_url"],
            connection_id=data["connection_id"],
        )


@dataclass
class AppConnectionResult:
    """Returned by apps.connect_complete() — confirms the connection is active."""

    status: str
    app: str

    @classmethod
    def from_dict(cls, data: dict) -> AppConnectionResult:
        return cls(
            status=data["status"],
            app=data["app"],
        )


@dataclass
class GoogleAdsCustomer:
    id: str
    descriptive_name: str
    manager: bool = False
    status: str = "ENABLED"

    @classmethod
    def from_dict(cls, data: dict) -> GoogleAdsCustomer:
        return cls(**data)


@dataclass
class GoogleAdsCustomers:
    data: list[GoogleAdsCustomer]
    refreshed: bool

    @classmethod
    def from_dict(cls, data: dict) -> GoogleAdsCustomers:
        return cls(
            data=[GoogleAdsCustomer.from_dict(item) for item in data.get("data", [])],
            refreshed=data["refreshed"],
        )


@dataclass
class GoogleSearchConsoleSite:
    site_url: str
    permission_level: str

    @classmethod
    def from_dict(cls, data: dict) -> GoogleSearchConsoleSite:
        return cls(
            site_url=data.get("site_url", data.get("siteUrl", "")),
            permission_level=data.get("permission_level", data.get("permissionLevel", "")),
        )


@dataclass
class GoogleSearchConsoleSites:
    data: list[GoogleSearchConsoleSite]
    refreshed: bool

    @classmethod
    def from_dict(cls, data: dict) -> GoogleSearchConsoleSites:
        return cls(
            data=[GoogleSearchConsoleSite.from_dict(item) for item in data.get("data", [])],
            refreshed=data["refreshed"],
        )


@dataclass
class AppAccountSelection:
    account_id: str

    @classmethod
    def from_dict(cls, data: dict) -> AppAccountSelection:
        return cls(account_id=data["account_id"])


@dataclass
class SlackWorkspace:
    team_id: str
    team_name: str | None = None
    connected_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> SlackWorkspace:
        return cls(**data)


@dataclass
class SlackWorkspaces:
    available: bool
    data: list[SlackWorkspace]

    @classmethod
    def from_dict(cls, data: dict) -> SlackWorkspaces:
        return cls(
            available=data["available"],
            data=[SlackWorkspace.from_dict(item) for item in data.get("data", [])],
        )


@dataclass
class SlackMember:
    id: str
    name: str
    avatar_url: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> SlackMember:
        return cls(**data)


@dataclass
class SlackChannel:
    id: str
    name: str
    team_id: str
    is_private: bool
    is_member: bool

    @classmethod
    def from_dict(cls, data: dict) -> SlackChannel:
        return cls(**data)


@dataclass
class SlackInstallInitiation:
    authorization_url: str

    @classmethod
    def from_dict(cls, data: dict) -> SlackInstallInitiation:
        return cls(authorization_url=data["authorization_url"])


@dataclass
class SlackClaimResult:
    status: str
    team_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> SlackClaimResult:
        return cls(status=data["status"], team_id=data.get("team_id"))


@dataclass
class AppProvisionResult:
    """Returned by apps.provision() — a platform-managed resource (e.g. a Twilio number)."""

    status: str
    app: str
    phone_number: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> AppProvisionResult:
        return cls(
            status=data["status"],
            app=data["app"],
            phone_number=data.get("phone_number"),
        )


# Legacy alias kept for backwards compatibility — use AppConnectionInitiation or AppConnectionResult
AppConnection = AppConnectionInitiation


@dataclass
class AgentRequest:
    """A question a mate asked the person's own agent, and its answer once there is one."""

    id: int
    run_id: int
    question: str
    status: str
    created_at: str
    teammate_id: int | None = None
    options: list[str] | None = None
    answer: str | None = None
    answered_by: str | None = None
    answered_at: str | None = None
    user_id: str | None = None
    delivery: str | None = None
    delivery_note: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> AgentRequest:
        return cls(
            id=data["id"],
            run_id=data["run_id"],
            question=data["question"],
            status=data["status"],
            created_at=data.get("created_at", ""),
            teammate_id=data.get("teammate_id"),
            options=data.get("options"),
            answer=data.get("answer"),
            answered_by=data.get("answered_by"),
            answered_at=data.get("answered_at"),
            user_id=data.get("user_id"),
            delivery=data.get("delivery"),
            delivery_note=data.get("delivery_note"),
        )


@dataclass
class Feedback:
    """Operator product feedback submitted to the m8tes team."""

    id: int
    title: str
    run_id: int | None
    created_at: str

    @classmethod
    def from_dict(cls, data: dict) -> Feedback:
        return cls(
            id=data["id"],
            title=data["title"],
            run_id=data.get("run_id"),
            created_at=data.get("created_at", ""),
        )


@dataclass
class RemovedContext:
    """Saved context an agent removed, restorable until ``restorable_until``."""

    id: int
    kind: str  # "memory", "document" or "learned_context"
    label: str
    content: str
    removed_at: str
    restorable_until: str
    teammate_id: int | None = None
    removed_by_run_id: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> RemovedContext:
        return cls(
            id=data["id"],
            kind=data["kind"],
            label=data["label"],
            content=data["content"],
            removed_at=data["removed_at"],
            restorable_until=data["restorable_until"],
            teammate_id=data.get("teammate_id"),
            removed_by_run_id=data.get("removed_by_run_id"),
        )


@dataclass
class RestoredContext:
    """The memory or document that came back, under its new id."""

    status: str
    kind: str
    id: int

    @classmethod
    def from_dict(cls, data: dict) -> RestoredContext:
        return cls(status=data["status"], kind=data["kind"], id=data["id"])


@dataclass
class Memory:
    """A saved memory for an end-user."""

    id: int
    user_id: str | None
    content: str
    source: str
    created_at: str
    # Which agent this memory is private to, or None for an account-wide one. `list()`
    # returns both kinds together, so this is how you tell them apart.
    agent_instance_id: int | None = None
    # Which Mate wrote this memory. Distinct from `agent_instance_id` (visibility): an
    # account-wide fact an agent saved has agent_instance_id=None, but the author is still
    # that Mate. None for human/API writes, or when the source run is gone.
    created_by_agent_instance_id: int | None = None
    # "personal" (about the person) or "company" (about their business). None means
    # UNCLASSIFIED. Memories predating the field were classified as "personal", so a null
    # today is one nobody has classified since — or a server too old to send the field.
    # Read `scope` to tell that apart from
    # a memory that cannot carry one.
    audience: str | None = None
    # Where the memory lives: "personal", "company", "teammate" or "account". A
    # teammate-scoped memory always reports audience=None because its audience IS its
    # agent — without this you cannot tell one from an unclassified account memory, and
    # trying to classify it is refused. Defaults to "account" against an older server.
    scope: str = "account"

    @classmethod
    def from_dict(cls, data: dict) -> Memory:
        return cls(
            id=data["id"],
            user_id=data.get("user_id"),
            content=data["content"],
            source=data.get("source", "api"),
            created_at=data.get("created_at", ""),
            agent_instance_id=data.get("agent_instance_id"),
            created_by_agent_instance_id=data.get("created_by_agent_instance_id"),
            audience=data.get("audience"),
            scope=data.get("scope", "account"),
        )


@dataclass
class Artifact:
    """A durable, shareable copy of a run output (metadata; bytes via ``download``)."""

    id: int
    name: str
    mime_type: str
    size_bytes: int
    version: int
    run_id: int
    content_url: str
    task_id: int | None = None
    agent_id: int | None = None
    user_id: str | None = None
    share_url: str | None = None
    created_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Artifact:
        return cls(
            id=data["id"],
            name=data["name"],
            mime_type=data["mime_type"],
            size_bytes=data["size_bytes"],
            version=data["version"],
            run_id=data["run_id"],
            content_url=data["content_url"],
            task_id=data.get("task_id"),
            agent_id=data.get("agent_id"),
            user_id=data.get("user_id"),
            share_url=data.get("share_url"),
            created_at=data.get("created_at"),
        )


@dataclass
class ArtifactShare:
    """An artifact's public read-only share link (POST /artifacts/{id}/share)."""

    share_token: str
    share_url: str

    @classmethod
    def from_dict(cls, data: dict) -> ArtifactShare:
        return cls(share_token=data["share_token"], share_url=data["share_url"])


@dataclass
class Document:
    """A company- or agent-scoped persistent document."""

    id: int
    scope: str
    name: str
    summary: str
    mime_type: str
    size_bytes: int
    source: str
    source_run_id: int | None = None
    agent_id: int | None = None
    user_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    preview: str = ""
    archived_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Document:
        return cls(
            id=data["id"],
            scope=data["scope"],
            name=data["name"],
            summary=data["summary"],
            mime_type=data["mime_type"],
            size_bytes=data["size_bytes"],
            source=data["source"],
            source_run_id=data.get("source_run_id"),
            agent_id=data.get("agent_id"),
            user_id=data.get("user_id"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
            preview=data.get("preview", ""),
            archived_at=data.get("archived_at"),
        )


@dataclass
class DocumentDetail(Document):
    """A persistent document with its full text content."""

    content: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> DocumentDetail:
        return cls(**Document.from_dict(data).__dict__, content=data["content"])


@dataclass
class PermissionRequest:
    """A pending or resolved tool permission request on a run."""

    request_id: str
    tool_name: str
    tool_input: dict | None
    status: str
    created_at: str
    resolved_at: str | None
    # SDK tool_use id of the gated call (None for older rows). Correlates the
    # approval UI to the exact tool_use under parallel tool calls.
    tool_use_id: str | None = None
    # True when the platform resolved the request itself: a question whose options
    # carried a "(Recommended)" label auto-continued after ~10 minutes without an
    # answer (or immediately for a non-blocking ask). Auto-selected answer values
    # in tool_input["answers"] end with an "[auto-selected …]" marker. Answering
    # an auto-resolved question via runs.answer() raises ConflictError
    # ("auto_continued") — send a follow-up message to redirect instead.
    auto_resolved: bool = False
    # Set only by runs.approve(): True when the decision actually spawned a resume,
    # False when it did not (the run was not paused, or the resume lost its status
    # CAS to a concurrent terminal transition). None on listings, which resume
    # nothing. `status == "allowed"` alone never means the mate picked the work
    # back up — check this before telling a human it did.
    resumed: bool | None = None
    # Only on that same approve response, and only when `resumed` is False because
    # the account is at its run limit. The decision is saved. The mate continues
    # once a run finishes. None on every other response, including a resume that
    # failed for a reason nothing will retry. `"capacity"` is the only value.
    resume_deferred: Literal["capacity"] | None = None
    # Actual saved cross-run Always allow outcome, on approve responses AND listings.
    # True only after the policy was persisted; False when it was not saved.
    # None for unresolved/legacy records or older servers. Combine with status=allowed.
    remembered: bool | None = None
    # Set only when a SUBAGENT asked, so an approver can tell the Mate apart from
    # work it delegated. Display metadata: the decision keys on the ACTION.
    agent_type: str | None = None
    # --- Server-composed approval copy -------------------------------------------
    # Render these rather than composing your own. `display_name` above all: it comes
    # from a curated map or the registered tool name, so a MATE cannot choose what the
    # action it is requesting is CALLED. A UI that shows `tool_name` instead is putting
    # agent-chosen text on a consent surface.
    display_name: str | None = None
    mate_name: str | None = None
    task_name: str | None = None
    consequence: str = ""
    ask_reason: str = ""
    surface: str = "command"
    surface_label: str | None = None
    # `[label, value]` pairs: redacted, humanised, opaque ids dropped. The call's own
    # arguments — agent data, shown because an approver needs to see what it does.
    fields: list[list[str]] | None = None
    # The mate's own ask. Present only on a gate a human can still act on. Render it on
    # surfaces with no transcript above the card (Slack, email, a list view).
    prose: str | None = None
    # False when the runtime skips allowlists for this tool, so a remembered decision
    # would be stored and then ignored. Omit any "always allow" control rather than
    # show one whose press cannot change the outcome.
    can_remember: bool = True
    # One plain sentence for why `can_remember` is False (a shared run, a command that is not on
    # the reviewed list, a field the rule does not know, a decision made each time). Written by
    # the server for the owner; show it where the control would be. None when it is offered.
    remember_blocked_reason: str | None = None
    # One plain sentence for exactly what an Always allow on this card covers (which action,
    # and whether any input is included). Written by the server; None when `can_remember` is False.
    remember_scope: str | None = None
    # False when the "always allow" control should start UNTICKED (force-ask floor:
    # spend, access, destroy). The control stays available; the default is opt-in.
    remember_default: bool = True
    # How long the gate stays open. Do NOT render it as a countdown: three clocks act on
    # a gate — the sandbox's poll, the reaper, and late approval, which stays valid while
    # the run is paused — so a timer from this one number would be wrong, and it would
    # manufacture urgency on a consent surface. Use it to tell a fresh gate from a stale
    # one. Defaults to the platform window when an older server omits it.
    timeout_seconds: int = 55
    # The script card: `origin` lists every origin the script may send to (joined by commas),
    # `sha256`, and a source preview (never the whole source). Set on `create_custom_script`
    # and on a later call to a script tool.
    script: dict[str, str] | None = None
    # Set when the gated call sends a message: `kind` (slack, email or message), `to`, `cc`,
    # `subject`, the exact `text` (redacted, cut at 4,000 characters), `truncated`, `more`
    # further sends in the same batch, `dm`, and a composed `heading` line.
    outbound: dict[str, object] | None = None

    @classmethod
    def from_dict(cls, data: dict) -> PermissionRequest:
        return cls(
            request_id=data["request_id"],
            tool_name=data["tool_name"],
            tool_input=data.get("tool_input"),
            status=data["status"],
            created_at=data.get("created_at", ""),
            agent_type=data.get("agent_type"),
            display_name=data.get("display_name"),
            mate_name=data.get("mate_name"),
            task_name=data.get("task_name"),
            consequence=data.get("consequence", ""),
            ask_reason=data.get("ask_reason", ""),
            surface=data.get("surface", "command"),
            surface_label=data.get("surface_label"),
            fields=data.get("fields"),
            prose=data.get("prose"),
            can_remember=data.get("can_remember", True),
            remember_blocked_reason=data.get("remember_blocked_reason"),
            remember_scope=data.get("remember_scope"),
            remember_default=data.get("remember_default", True),
            timeout_seconds=data.get("timeout_seconds", 55),
            resolved_at=data.get("resolved_at"),
            tool_use_id=data.get("tool_use_id"),
            auto_resolved=data.get("auto_resolved", False),
            resumed=data.get("resumed"),
            resume_deferred=data.get("resume_deferred"),
            remembered=data.get("remembered"),
            script=data.get("script"),
            outbound=data.get("outbound"),
        )

    @property
    def is_plan_approval(self) -> bool:
        """True if this is a plan mode approval pause (agent proposing a plan)."""
        if self.tool_name != "AskUserQuestion" or not self.tool_input:
            return False
        return any(q.get("header") == "Plan Approval" for q in self.tool_input.get("questions", []))

    @property
    def plan_text(self) -> str | None:
        """The proposed plan text. Only set for plan approval requests."""
        if not self.is_plan_approval or not self.tool_input:
            return None
        for q in self.tool_input.get("questions", []):
            if q.get("header") == "Plan Approval":
                return q.get("question") or None
        return None


@dataclass
class PermissionPolicy:
    """A pre-configured tool permission policy."""

    id: int
    # None for an account-level policy (one that applies to runs carrying no user_id).
    user_id: str | None
    tool_name: str
    created_at: str
    # Which surface minted the grant ("run_approval" / "api"); None on legacy rows.
    source: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> PermissionPolicy:
        return cls(
            id=data["id"],
            user_id=data.get("user_id"),
            tool_name=data["tool_name"],
            created_at=data.get("created_at", ""),
            source=data.get("source"),
        )


@dataclass
class PermissionModeResponse:
    """Current permission mode for a run."""

    permission_mode: str

    @classmethod
    def from_dict(cls, data: dict) -> PermissionModeResponse:
        return cls(permission_mode=data["permission_mode"])


@dataclass
class Webhook:
    """A registered webhook endpoint."""

    id: int
    url: str
    events: list[str]
    secret: str | None
    active: bool
    created_at: str
    updated_at: str | None = None
    user_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Webhook:
        return cls(
            id=data["id"],
            url=data["url"],
            events=data.get("events", []),
            secret=data.get("secret"),
            active=data.get("active", True),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
            user_id=data.get("user_id"),
        )


@dataclass
class WebhookDelivery:
    """A webhook delivery attempt."""

    id: int
    webhook_endpoint_id: int
    event_type: str
    event_id: str
    run_id: int
    status: str
    response_status_code: int | None
    response_body: str | None
    attempts: int
    next_retry_at: str | None
    created_at: str

    @classmethod
    def from_dict(cls, data: dict) -> WebhookDelivery:
        return cls(
            id=data["id"],
            webhook_endpoint_id=data["webhook_endpoint_id"],
            event_type=data["event_type"],
            event_id=data["event_id"],
            run_id=data["run_id"],
            status=data["status"],
            response_status_code=data.get("response_status_code"),
            response_body=data.get("response_body"),
            attempts=data.get("attempts", 0),
            next_retry_at=data.get("next_retry_at"),
            created_at=data.get("created_at", ""),
        )


@dataclass
class EndUser:
    """A structured end-user profile."""

    id: int
    user_id: str
    name: str | None
    email: str | None
    company: str | None
    metadata: dict | None
    created_at: str
    updated_at: str | None = None
    # Per-individual sub-cap overrides (None = inherit account defaults).
    run_limit: int | None = None
    cost_limit_cents: int | None = None
    rate_per_minute: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> EndUser:
        return cls(
            id=data["id"],
            user_id=data["user_id"],
            name=data.get("name"),
            email=data.get("email"),
            company=data.get("company"),
            metadata=data.get("metadata"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at"),
            run_limit=data.get("run_limit"),
            cost_limit_cents=data.get("cost_limit_cents"),
            rate_per_minute=data.get("rate_per_minute"),
        )


@dataclass
class EndUserUsage:
    """One end-user's usage for the current billing period."""

    id: int
    user_id: str
    runs_used: int
    cost_used: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    last_active_at: str | None
    runs_limit: int | None
    cost_limit_cents: int | None
    period_end: str
    rate_per_minute: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> EndUserUsage:
        return cls(
            id=data["id"],
            user_id=data["user_id"],
            runs_used=data["runs_used"],
            cost_used=data["cost_used"],
            input_tokens=data["input_tokens"],
            output_tokens=data["output_tokens"],
            total_tokens=data["total_tokens"],
            last_active_at=data.get("last_active_at"),
            runs_limit=data.get("runs_limit"),
            cost_limit_cents=data.get("cost_limit_cents"),
            period_end=data.get("period_end", ""),
            rate_per_minute=data.get("rate_per_minute"),
        )


@dataclass
class AccountSettings:
    """Account-level settings."""

    # Per-end-user (multi-tenant) sub-caps; None = no cap.
    per_end_user_run_limit: int | None = None
    per_end_user_cost_limit_cents: int | None = None
    per_end_user_rate_per_minute: int | None = None
    # Data retention: "standard" or "metadata_only" (zero data retention).
    retention_mode: str = "standard"
    # Strict multi-tenant mode: user_id required on every scoped request.
    require_end_user_id: bool = False
    # Whether a run waiting on your approval emails you / DMs you on Slack.
    approval_email_enabled: bool = True
    approval_slack_enabled: bool = True
    # Whether a finished run you started and have not viewed is emailed / Slack-DMed to you.
    result_email_enabled: bool = True
    result_slack_enabled: bool = True
    # Where to try first when a run waits on you. None = the default order.
    preferred_approval_channel: str | None = None
    # Which finished-run place the preferences page shows. None = no explicit choice.
    result_notify_channel: str | None = None
    # How hard new runs think when nothing else names a depth. None = the platform default.
    default_effort: str | None = None
    # What mates may send you outside the app: "all", "needs_you" or "off".
    contact_email: str = "all"
    contact_slack: str = "all"
    # Only urgent messages on Saturday and Sunday in contact_timezone (None = UTC).
    quiet_weekends: bool = False
    contact_timezone: str | None = None
    # Your own words about how to reach you, read by mates.
    contact_note: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> AccountSettings:
        return cls(
            per_end_user_run_limit=data.get("per_end_user_run_limit"),
            per_end_user_cost_limit_cents=data.get("per_end_user_cost_limit_cents"),
            per_end_user_rate_per_minute=data.get("per_end_user_rate_per_minute"),
            retention_mode=data.get("retention_mode", "standard"),
            require_end_user_id=data.get("require_end_user_id", False),
            approval_email_enabled=data.get("approval_email_enabled", True),
            approval_slack_enabled=data.get("approval_slack_enabled", True),
            result_email_enabled=data.get("result_email_enabled", True),
            result_slack_enabled=data.get("result_slack_enabled", True),
            preferred_approval_channel=data.get("preferred_approval_channel"),
            result_notify_channel=data.get("result_notify_channel"),
            default_effort=data.get("default_effort"),
            contact_email=data.get("contact_email", "all"),
            contact_slack=data.get("contact_slack", "all"),
            quiet_weekends=data.get("quiet_weekends", False),
            contact_timezone=data.get("contact_timezone"),
            contact_note=data.get("contact_note"),
        )


@dataclass
class ApiKeyInfo:
    """Current API key state (masked — the secret is never returned here)."""

    has_key: bool
    prefix: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> ApiKeyInfo:
        return cls(has_key=data["has_key"], prefix=data.get("prefix"))


@dataclass
class ApiKeyRotated:
    """A freshly rotated API key. ``api_key`` is shown ONCE — store it now."""

    api_key: str
    prefix: str

    @classmethod
    def from_dict(cls, data: dict) -> ApiKeyRotated:
        return cls(api_key=data["api_key"], prefix=data["prefix"])


@dataclass
class ApiKeyCreated:
    """A newly created or rotated named key. ``api_key`` is shown ONCE — store it now."""

    id: int
    name: str
    api_key: str
    prefix: str
    expires_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> ApiKeyCreated:
        return cls(
            id=data["id"],
            name=data["name"],
            api_key=data["api_key"],
            prefix=data["prefix"],
            expires_at=data.get("expires_at"),
        )


@dataclass
class NamedApiKey:
    """A managed API key (no secret — the key value is never returned in a list)."""

    id: int
    name: str
    prefix: str
    created_at: str
    active: bool
    last_used_at: str | None = None
    expires_at: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> NamedApiKey:
        return cls(
            id=data["id"],
            name=data["name"],
            prefix=data["prefix"],
            created_at=data.get("created_at", ""),
            active=data.get("active", True),
            last_used_at=data.get("last_used_at"),
            expires_at=data.get("expires_at"),
        )


@dataclass
class SignupResult:
    """Returned by m8tes.signup() — new account with API key.

    `verification` is "pending" until the user clicks the one-tap activation link
    emailed to them, then "verified". The link itself is never returned here: an API
    key holder must not also hold a login-as-the-user link. Poll client.auth.is_verified()
    (or use signup_and_wait) to learn when the user has activated.
    """

    api_key: str
    email: str
    message: str
    verification: str = "pending"

    @classmethod
    def from_dict(cls, data: dict) -> SignupResult:
        return cls(
            api_key=data["api_key"],
            email=data["email"],
            message=data["message"],
            verification=data.get("verification", "pending"),
        )


@dataclass
class TokenResult:
    """Returned by m8tes.get_token() — newly generated API key."""

    api_key: str
    email: str
    message: str

    @classmethod
    def from_dict(cls, data: dict) -> TokenResult:
        return cls(api_key=data["api_key"], email=data["email"], message=data["message"])


@dataclass
class Usage:
    """Billing usage and limits for the authenticated user.

    Overage fields (opt-in usage overage), trial_ends_at, and free-path
    eligibility are optional with safe defaults so older backends that omit
    them don't break parsing. Eligibility fails closed when absent.
    """

    plan: str
    runs_used: int
    runs_limit: int
    cost_used: str
    cost_limit: str
    period_end: str
    subscription_status: str | None
    # Current paid subscription cadence, when known.
    subscription_billing_period: str | None = None
    # Whether this account may currently activate the BYO-model Hobby plan.
    free_path_available: bool = False
    # Opt-in usage overage — meter your own spend against the per-account cap.
    overage_enabled: bool = False
    overage_used_cents: int = 0
    overage_cap_cents: int = 0
    overage_rate_cents: int = 0
    trial_ends_at: str | None = None
    # True when the account bypasses run/cost gates (internal/test accounts).
    unlimited_runs: bool = False
    # Runs executing right now, and how many may run at once for this account (plan,
    # prepaid-wallet lane, or a limit we set for it). None = no cap. On a paid plan it
    # is a default we raise on request (support@m8tes.ai). A start past it waits for a
    # slot or gets a 429 SANDBOX_CONCURRENCY_LIMIT.
    concurrent_runs: int = 0
    concurrent_runs_limit: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Usage:
        return cls(
            plan=data["plan"],
            runs_used=data["runs_used"],
            runs_limit=data["runs_limit"],
            cost_used=data["cost_used"],
            cost_limit=data["cost_limit"],
            period_end=data["period_end"],
            subscription_status=data.get("subscription_status"),
            subscription_billing_period=data.get("subscription_billing_period"),
            free_path_available=bool(data.get("free_path_available", False)),
            overage_enabled=data.get("overage_enabled", False),
            overage_used_cents=data.get("overage_used_cents", 0),
            overage_cap_cents=data.get("overage_cap_cents", 0),
            overage_rate_cents=data.get("overage_rate_cents", 0),
            trial_ends_at=data.get("trial_ends_at"),
            unlimited_runs=bool(data.get("unlimited_runs", False)),
            concurrent_runs=data.get("concurrent_runs", 0),
            concurrent_runs_limit=data.get("concurrent_runs_limit"),
        )


@dataclass
class Plan:
    """A public Hobby or paid plan from the canonical catalog. Prices are in cents."""

    slug: str
    display_name: str
    included_runs: int
    monthly_price_cents: int
    annual_price_cents: int
    overage_rate_cents: int
    inference_mode: Literal["own_subscription", "platform"] = "platform"
    overage_available: bool = False
    # Per-period model-spend fair-use cap; 0 when the server predates the field.
    fair_use_cost_limit_cents: int = 0
    # Runs this plan may execute at once; 0 when the server predates the field.
    max_concurrent_runs: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> Plan:
        return cls(
            slug=data["slug"],
            display_name=data["display_name"],
            included_runs=data["included_runs"],
            monthly_price_cents=data["monthly_price_cents"],
            annual_price_cents=data["annual_price_cents"],
            overage_rate_cents=data["overage_rate_cents"],
            inference_mode=data.get("inference_mode", "platform"),
            overage_available=bool(data.get("overage_available", False)),
            fair_use_cost_limit_cents=data.get("fair_use_cost_limit_cents", 0),
            max_concurrent_runs=data.get("max_concurrent_runs", 0),
        )


@dataclass
class SubscriptionCheckout:
    """Stripe redirect created for a subscription purchase or plan change."""

    url: str
    destination: Literal["checkout", "portal", "sales"]

    @classmethod
    def from_dict(cls, data: dict) -> SubscriptionCheckout:
        return cls(url=data["url"], destination=data.get("destination", "checkout"))


@dataclass
class TokenTransaction:
    """One prepaid token-balance ledger entry (micro-USD; debits are negative)."""

    type: str
    amount_micros: int
    balance_after_micros: int
    run_id: int | None
    description: str | None
    created_at: str
    # Stable row id, and the Stripe-hosted receipt for rows that were actually paid
    # for. `receipt_url` is None on debits and on grants/adjustments, which have no
    # payment behind them. Same value `billing.receipts()` serves.
    id: int | None = None
    receipt_url: str | None = None
    # True when Stripe issued an invoice for this top-up; fetch it with
    # `billing.invoice(id)`. False on debits, grants, auto-reloads and older top-ups.
    has_invoice: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> TokenTransaction:
        return cls(
            type=data["type"],
            amount_micros=data["amount_micros"],
            balance_after_micros=data["balance_after_micros"],
            run_id=data.get("run_id"),
            description=data.get("description"),
            created_at=data["created_at"],
            id=data.get("id"),
            receipt_url=data.get("receipt_url"),
            has_invoice=data.get("has_invoice", False),
        )


@dataclass
class Balance:
    """Prepaid token balance + recent ledger (for accounts on prepaid billing).

    Balances are micro-USD (1e-6 USD); `balance_usd` is a rounded display string. Runs
    debit this balance at the per-token prices on the models list.
    """

    balance_micros: int
    balance_usd: str
    currency: str
    # Warning thresholds (micro-USD): low is configurable; critical is 20% of it; depleted is 0.
    low_balance_threshold_micros: int
    critical_balance_threshold_micros: int
    transactions: list[TokenTransaction]
    # Auto-reload: when enabled, a balance below threshold_cents triggers an off-session
    # charge of amount_cents to the saved card. Configure via set_auto_reload().
    auto_reload_enabled: bool = False
    auto_reload_threshold_cents: int | None = None
    auto_reload_amount_cents: int | None = None
    # Promotional grant actually credited on this wallet (ledger), in cents — 0 if none.
    # 0 for new accounts. Older API accounts can still hold a promotional grant.
    starter_credit_cents: int = 0
    has_paid_topup: bool = False
    # This account's top-up limits, in cents. The maximum depends on the plan.
    min_topup_cents: int | None = None
    max_topup_cents: int | None = None
    max_auto_reload_cents: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Balance:
        return cls(
            balance_micros=data["balance_micros"],
            balance_usd=data["balance_usd"],
            currency=data["currency"],
            low_balance_threshold_micros=data.get("low_balance_threshold_micros", 0),
            critical_balance_threshold_micros=data.get("critical_balance_threshold_micros", 0),
            transactions=[TokenTransaction.from_dict(t) for t in data.get("transactions", [])],
            auto_reload_enabled=data.get("auto_reload_enabled", False),
            auto_reload_threshold_cents=data.get("auto_reload_threshold_cents"),
            auto_reload_amount_cents=data.get("auto_reload_amount_cents"),
            starter_credit_cents=data.get("starter_credit_cents", 0),
            has_paid_topup=data.get("has_paid_topup", False),
            min_topup_cents=data.get("min_topup_cents"),
            max_topup_cents=data.get("max_topup_cents"),
            max_auto_reload_cents=data.get("max_auto_reload_cents"),
        )


def _usage_lanes(data: dict) -> dict:
    """The token/cost lanes shared by every usage shape — one extraction, reused by
    UsageTotals / UsageModelSlice / UsageBucket so adding a lane touches one place."""
    return {
        "input_tokens": data.get("input_tokens", 0),
        "output_tokens": data.get("output_tokens", 0),
        "cache_read_tokens": data.get("cache_read_tokens", 0),
        "cache_creation_tokens": data.get("cache_creation_tokens", 0),
        "total_tokens": data.get("total_tokens", 0),
        "cost_usd": data.get("cost_usd", "0"),
    }


@dataclass
class UsageTotals:
    """Token + USD totals over a usage-timeseries window."""

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    total_tokens: int
    cost_usd: str

    @classmethod
    def from_dict(cls, data: dict) -> UsageTotals:
        return cls(**_usage_lanes(data))


@dataclass
class UsageModelSlice(UsageTotals):
    """One model's share of a day bucket ("unknown" for pre-attribution history)."""

    model: str = "unknown"

    @classmethod
    def from_dict(cls, data: dict) -> UsageModelSlice:
        return cls(**_usage_lanes(data), model=data.get("model", "unknown"))


@dataclass
class UsageBucket(UsageTotals):
    """One UTC-day bucket of token + USD usage (ISO date string)."""

    date: str = ""
    # Per-model slices — populated only when the series was requested with
    # group_by="model"; None otherwise.
    models: list[UsageModelSlice] | None = None

    @classmethod
    def from_dict(cls, data: dict) -> UsageBucket:
        return cls(
            **_usage_lanes(data),
            date=data.get("date", ""),
            models=(
                [UsageModelSlice.from_dict(s) for s in data["models"]]
                if data.get("models") is not None
                else None
            ),
        )


@dataclass
class UsageTimeseries:
    """Daily usage buckets, zero-filled across [start_date, end_date] (UTC days)."""

    start_date: str
    end_date: str
    buckets: list[UsageBucket]
    totals: UsageTotals

    @classmethod
    def from_dict(cls, data: dict) -> UsageTimeseries:
        return cls(
            start_date=data.get("start_date", ""),
            end_date=data.get("end_date", ""),
            buckets=[UsageBucket.from_dict(b) for b in data.get("buckets", [])],
            totals=UsageTotals.from_dict(data.get("totals", {})),
        )


@dataclass
class UsageBreakdownTotals:
    """Run counts and plan use over a usage-breakdown window.

    `total_tokens` is the sum of each run's whole-run total, counted once per run. A
    run's total re-counts the conversation on every model request, so it measures
    load on the model plan, not work done: compare with `UsageBreakdownGroup.share_of_use`.
    """

    runs: int
    delivered_runs: int
    metered_runs: int
    total_tokens: int

    @classmethod
    def from_dict(cls, data: dict) -> UsageBreakdownTotals:
        return cls(
            runs=data.get("runs", 0),
            delivered_runs=data.get("delivered_runs", 0),
            metered_runs=data.get("metered_runs", 0),
            total_tokens=data.get("total_tokens", 0),
        )


@dataclass
class UsageBreakdownGroup(UsageBreakdownTotals):
    """One teammate's or one task's runs and plan use in a usage-breakdown window.

    `id` is the teammate id (`group_by="teammate"`) or the task id (`group_by="task"`);
    `None` groups the runs that came from no task. `share_of_use` is a fraction (0 to 1)
    of the window's `totals.total_tokens`. `median_run_tokens` is what one run of this
    group usually uses, or `None` when no run was metered.
    """

    id: int | None = None
    share_of_use: float = 0.0
    median_run_tokens: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> UsageBreakdownGroup:
        return cls(
            runs=data.get("runs", 0),
            delivered_runs=data.get("delivered_runs", 0),
            metered_runs=data.get("metered_runs", 0),
            total_tokens=data.get("total_tokens", 0),
            id=data.get("id"),
            share_of_use=data.get("share_of_use", 0.0),
            median_run_tokens=data.get("median_run_tokens"),
        )


@dataclass
class UsageBreakdown:
    """Runs, delivered runs and plan use per teammate or task over a UTC-day window."""

    group_by: str
    start_date: str
    end_date: str
    groups: list[UsageBreakdownGroup]
    has_more: bool
    # The whole window, not only the groups returned: `share_of_use` reads against it.
    totals: UsageBreakdownTotals

    @classmethod
    def from_dict(cls, data: dict) -> UsageBreakdown:
        return cls(
            group_by=data.get("group_by", ""),
            start_date=data.get("start_date", ""),
            end_date=data.get("end_date", ""),
            groups=[UsageBreakdownGroup.from_dict(g) for g in data.get("groups", [])],
            has_more=data.get("has_more", False),
            totals=UsageBreakdownTotals.from_dict(data.get("totals", {})),
        )


@dataclass
class Receipt:
    """One prepaid top-up with its Stripe-hosted receipt link (may be None when
    the underlying checkout session is no longer retrievable)."""

    id: int
    amount_cents: int
    currency: str
    description: str | None
    receipt_url: str | None
    created_at: str
    # True when `billing.invoice(id)` has a Stripe invoice PDF to return.
    has_invoice: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> Receipt:
        return cls(
            id=data.get("id", 0),
            amount_cents=data.get("amount_cents", 0),
            currency=data.get("currency", "usd"),
            description=data.get("description"),
            receipt_url=data.get("receipt_url"),
            created_at=data.get("created_at", ""),
            has_invoice=data.get("has_invoice", False),
        )


@dataclass
class Invoice:
    """Fresh Stripe invoice links for one top-up. The links expire, so fetch one with
    `billing.invoice(receipt_id)` right before use instead of storing it."""

    receipt_id: int
    number: str | None
    invoice_pdf_url: str | None
    hosted_invoice_url: str | None

    @classmethod
    def from_dict(cls, data: dict) -> Invoice:
        return cls(
            receipt_id=data["receipt_id"],
            number=data.get("number"),
            invoice_pdf_url=data.get("invoice_pdf_url"),
            hosted_invoice_url=data.get("hosted_invoice_url"),
        )


@dataclass
class TeammateTemplate:
    """A pre-built agent template from the public catalog.

    Use `slug` with `client.agents.create(from_template=slug)`. The nested
    task/question lists are kept as plain dicts (read e.g. `t.default_tasks[0]["slug"]`).
    """

    slug: str
    name: str
    description: str
    logo_ref: str
    required_integrations: list[str]
    role: str | None = None
    goals: str | None = None
    default_tasks: list[dict] = field(default_factory=list)
    bootstrap_tasks: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> TeammateTemplate:
        return cls(
            slug=data["slug"],
            name=data["name"],
            description=data.get("description", ""),
            logo_ref=data.get("logo_ref", ""),
            required_integrations=data.get("required_integrations", []),
            role=data.get("role"),
            goals=data.get("goals"),
            default_tasks=data.get("default_tasks", []),
            bootstrap_tasks=data.get("bootstrap_tasks", []),
            questions=data.get("questions", []),
        )


@dataclass
class Lesson:
    """A lesson a task's agent has saved for future runs."""

    id: str
    text: str
    when_applicable: str
    created_at: str
    last_reaffirmed_at: str
    source_run_id: int | None = None
    reaffirm_count: int = 0

    @classmethod
    def from_dict(cls, data: dict) -> Lesson:
        return cls(
            id=data["id"],
            text=data.get("text", ""),
            when_applicable=data.get("when_applicable", ""),
            created_at=data.get("created_at", ""),
            last_reaffirmed_at=data.get("last_reaffirmed_at", ""),
            source_run_id=data.get("source_run_id"),
            reaffirm_count=data.get("reaffirm_count", 0),
        )


@dataclass
class LessonList:
    """A task's lessons plus capacity metadata."""

    data: list[Lesson]
    capacity_used: int
    capacity_limit: int

    @classmethod
    def from_dict(cls, data: dict) -> LessonList:
        return cls(
            data=[Lesson.from_dict(d) for d in data.get("data", [])],
            capacity_used=data.get("capacity_used", 0),
            capacity_limit=data.get("capacity_limit", 0),
        )


@dataclass
class McpServer:
    """A user-defined custom tool server (BYO REST endpoints exposed as agent tools).

    The auth secret is write-only (set on create/update, never returned) — ``has_secret``
    reports whether one is stored. Attach to an agent by passing ``slug`` in the
    agent's ``tools=[...]`` list.
    """

    id: int
    slug: str
    name: str
    url: str
    kind: str
    auth_type: str
    status: str
    description: str | None = None
    tool_defs: list[dict[str, Any]] = field(default_factory=list)
    has_secret: bool = False
    auto_approve: bool = False
    # "personal" (default): only you. "organization": members of your organization who run a
    # Mate you shared can use this tool.
    visibility: Literal["personal", "organization"] = "personal"
    user_id: str | None = None
    created_at: str = ""
    updated_at: str = ""
    script_sha256: str | None = None
    script_allowlist: list[str] = field(default_factory=list)
    # auth_type="oauth2": the host the owner signs in at; has_secret is True once they have.
    sign_in_host: str | None = None
    # The agent that set this tool up; None when a person did (or it predates the record).
    created_by_teammate_id: int | None = None
    # Agents this tool is attached to (archived agents left out).
    teammate_ids: list[int] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> McpServer:
        return cls(
            id=data["id"],
            slug=data["slug"],
            name=data["name"],
            url=data["url"],
            kind=data.get("kind", "rest_api"),
            auth_type=data.get("auth_type", "none"),
            status=data.get("status", "active"),
            description=data.get("description"),
            tool_defs=data.get("tool_defs", []),
            has_secret=data.get("has_secret", False),
            auto_approve=data.get("auto_approve", False),
            visibility=data.get("visibility", "personal"),
            user_id=data.get("user_id"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            script_sha256=data.get("script_sha256"),
            script_allowlist=data.get("script_allowlist") or [],
            sign_in_host=data.get("sign_in_host"),
            created_by_teammate_id=data.get("created_by_teammate_id"),
            teammate_ids=data.get("teammate_ids") or [],
        )


@dataclass
class Skill:
    """A user/agent-authored Agent Skill (a markdown SKILL.md playbook the agent loads
    on demand). ``scope`` is "account" (all Mates) or "teammate" (one Mate, ``teammate_id``).
    ``source`` is "user" or "agent"; for an agent's skill, ``created_by_teammate_id`` names
    the agent that wrote it, whatever its scope. Skills the agent loads at run start guide
    its work."""

    id: int
    slug: str
    name: str
    description: str
    body: str
    scope: str
    source: str
    status: str
    teammate_id: int | None = None
    user_id: str | None = None
    created_at: str = ""
    updated_at: str = ""
    created_by_teammate_id: int | None = None

    @classmethod
    def from_dict(cls, data: dict) -> Skill:
        return cls(
            id=data["id"],
            slug=data["slug"],
            name=data["name"],
            description=data["description"],
            body=data["body"],
            scope=data.get("scope", "account"),
            source=data.get("source", "user"),
            status=data.get("status", "active"),
            teammate_id=data.get("teammate_id"),
            user_id=data.get("user_id"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            created_by_teammate_id=data.get("created_by_teammate_id"),
        )


@dataclass
class InvokableSkill:
    """A skill the operator can slash-invoke (``/slug`` or ``skill=`` on a run).

    ``kind`` is ``platform`` for curated built-ins (e.g. make-skill), ``custom`` for
    account/teammate skills, or ``repo`` for a skill committed in the repository the
    teammate is bound to. Bodies are never included.
    """

    slug: str
    name: str
    description: str
    kind: str

    @classmethod
    def from_dict(cls, data: dict) -> InvokableSkill:
        return cls(
            slug=data["slug"],
            name=data["name"],
            description=data["description"],
            kind=data["kind"],
        )


@dataclass
class ValueUseCase:
    """A business responsibility inferred from actual agent work."""

    id: int
    name: str
    goal: str
    status: str
    measurement_model: dict[str, Any]
    responsible_user_id: int | None
    source_run_id: int | None
    user_id: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_dict(cls, data: dict) -> ValueUseCase:
        return cls(
            id=data["id"],
            name=data["name"],
            goal=data["goal"],
            status=data["status"],
            measurement_model=data.get("measurement_model", {}),
            responsible_user_id=data.get("responsible_user_id"),
            source_run_id=data.get("source_run_id"),
            user_id=data.get("user_id"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )


@dataclass
class ValueObservation:
    """One measured, attributed, estimated, or unquantified outcome."""

    id: int
    use_case_id: int
    kind: str
    evidence_level: str
    title: str
    amount_usd: str | None
    metric_name: str | None
    metric_value: str | None
    metric_unit: str | None
    evidence: list[dict[str, Any]]
    source_run_id: int | None
    observed_at: str
    confirmation_status: str
    confirmed_by_user_id: int | None
    confirmed_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_dict(cls, data: dict) -> ValueObservation:
        return cls(
            id=data["id"],
            use_case_id=data["use_case_id"],
            kind=data["kind"],
            evidence_level=data["evidence_level"],
            title=data["title"],
            amount_usd=data.get("amount_usd"),
            metric_name=data.get("metric_name"),
            metric_value=data.get("metric_value"),
            metric_unit=data.get("metric_unit"),
            evidence=data.get("evidence", []),
            source_run_id=data.get("source_run_id"),
            observed_at=data["observed_at"],
            confirmation_status=data["confirmation_status"],
            confirmed_by_user_id=data.get("confirmed_by_user_id"),
            confirmed_at=data.get("confirmed_at"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
        )


@dataclass
class ValueUseCaseReport:
    """Cost and evidenced value for one inferred use case in a report window."""

    use_case: ValueUseCase
    cost_usd: str
    verified_value_usd: str
    pending_value_usd: str
    verified_value_by_kind: dict[str, str]
    pending_value_by_kind: dict[str, str]
    unquantified_observations: int
    benefit_cost_multiple: str | None
    roi: str | None

    @classmethod
    def from_dict(cls, data: dict) -> ValueUseCaseReport:
        return cls(
            use_case=ValueUseCase.from_dict(data["use_case"]),
            cost_usd=data["cost_usd"],
            verified_value_usd=data["verified_value_usd"],
            pending_value_usd=data["pending_value_usd"],
            verified_value_by_kind=data.get("verified_value_by_kind", {}),
            pending_value_by_kind=data.get("pending_value_by_kind", {}),
            unquantified_observations=data.get("unquantified_observations", 0),
            benefit_cost_multiple=data.get("benefit_cost_multiple"),
            roi=data.get("roi"),
        )


@dataclass
class ValueReport:
    """Executive value summary for a period."""

    start_date: str
    end_date: str
    metered_cost_usd: str
    attributed_cost_usd: str
    shared_cost_usd: str
    unattributed_cost_usd: str
    verified_value_usd: str
    pending_value_usd: str
    verified_value_by_kind: dict[str, str]
    pending_value_by_kind: dict[str, str]
    benefit_cost_multiple: str | None
    roi: str | None
    use_cases: list[ValueUseCaseReport]

    @classmethod
    def from_dict(cls, data: dict) -> ValueReport:
        return cls(
            start_date=data["start_date"],
            end_date=data["end_date"],
            metered_cost_usd=data["metered_cost_usd"],
            attributed_cost_usd=data["attributed_cost_usd"],
            shared_cost_usd=data["shared_cost_usd"],
            unattributed_cost_usd=data["unattributed_cost_usd"],
            verified_value_usd=data["verified_value_usd"],
            pending_value_usd=data["pending_value_usd"],
            verified_value_by_kind=data.get("verified_value_by_kind", {}),
            pending_value_by_kind=data.get("pending_value_by_kind", {}),
            benefit_cost_multiple=data.get("benefit_cost_multiple"),
            roi=data.get("roi"),
            use_cases=[ValueUseCaseReport.from_dict(row) for row in data.get("use_cases", [])],
        )


@dataclass
class TeamMember:
    """One seat in an organization. `user_id` is the member's account id (an int),
    not a v2 end-user scope."""

    user_id: int
    email: str
    name: str
    role: str
    # Only set on the transfer_ownership response: kinds of likely-secret text the team's
    # runs now read. Empty everywhere else.
    sensitive_content_warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> TeamMember:
        return cls(
            user_id=data["user_id"],
            email=data["email"],
            name=data["name"],
            role=data["role"],
            sensitive_content_warnings=list(data.get("sensitive_content_warnings") or []),
        )


@dataclass
class TeamInvite:
    """A pending (or settled) email invite. The token itself travels only in the email."""

    id: int
    email: str
    role: str
    status: str
    expires_at: str
    created_at: str
    # Kinds of likely-secret content in the org's shared docs/context that the invitee
    # will be able to read once they accept; empty when clean.
    sensitive_content_warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> TeamInvite:
        return cls(
            id=data["id"],
            email=data["email"],
            role=data["role"],
            status=data["status"],
            expires_at=data.get("expires_at", ""),
            created_at=data.get("created_at", ""),
            sensitive_content_warnings=list(data.get("sensitive_content_warnings") or []),
        )


@dataclass
class TeamOrg:
    """An organization the account belongs to, with its seats. `invites` is populated
    only for owner/admin seats."""

    id: int
    name: str
    type: str
    my_role: str
    members: list[TeamMember] = field(default_factory=list)
    invites: list[TeamInvite] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> TeamOrg:
        return cls(
            id=data["id"],
            name=data["name"],
            type=data["type"],
            my_role=data["my_role"],
            members=[TeamMember.from_dict(m) for m in data.get("members", [])],
            invites=[TeamInvite.from_dict(i) for i in data.get("invites", [])],
        )


@dataclass
class TeamInvitePreview:
    """What an invite token grants. `valid` is false once it is expired/revoked/settled."""

    organization_name: str
    inviter_name: str
    email: str
    role: str
    valid: bool
    matches_current_user: bool

    @classmethod
    def from_dict(cls, data: dict) -> TeamInvitePreview:
        return cls(
            organization_name=data["organization_name"],
            inviter_name=data["inviter_name"],
            email=data["email"],
            role=data["role"],
            valid=data["valid"],
            matches_current_user=data["matches_current_user"],
        )


@dataclass
class TeamMembership:
    """The seat granted by accepting an invite."""

    organization_id: int
    organization_name: str
    role: str

    @classmethod
    def from_dict(cls, data: dict) -> TeamMembership:
        return cls(
            organization_id=data["organization_id"],
            organization_name=data["organization_name"],
            role=data["role"],
        )


# Canonical naming: "agent" is the developer-facing term; Teammate is the same
# class under its legacy name. Since the legacy v1 SDK was deleted (3.0.0), this
# alias IS the package-level `m8tes.Agent`.
Agent = Teammate
AgentTemplate = TeammateTemplate


@dataclass
class AppExternalOAuthInitiation:
    authorization_url: str
    state: str
    expires_in: int = 1800

    @classmethod
    def from_dict(cls, data: dict) -> AppExternalOAuthInitiation:
        return cls(
            authorization_url=data["authorization_url"],
            state=data["state"],
            expires_in=data.get("expires_in", 1800),
        )


JudgmentContent = str | dict[str, Any] | list[Any]


class JudgmentChoiceQuestion(TypedDict):
    type: Literal["choice"]
    instructions: str
    criteria: dict[str, str | None]


class JudgmentNoulQuestion(TypedDict):
    type: Literal["noul"]
    instructions: str
    criteria: NotRequired[dict[Literal["true", "false"], str] | None]


class JudgmentScoreQuestion(TypedDict):
    type: Literal["score"]
    instructions: str
    criteria: list[str]


JudgmentQuestion = JudgmentChoiceQuestion | JudgmentNoulQuestion | JudgmentScoreQuestion


class JudgmentClaim(TypedDict):
    id: str
    text: str
    evidence_ids: list[str]


class JudgmentSource(TypedDict):
    type: Literal["document", "tool_result"]
    id: int


class JudgmentInlineEvidence(TypedDict):
    id: str
    text: str


class JudgmentReferencedEvidence(TypedDict):
    id: str
    source: JudgmentSource


JudgmentEvidence = JudgmentInlineEvidence | JudgmentReferencedEvidence


class JudgmentChoiceAnswer(TypedDict):
    type: Literal["choice"]
    choice: str
    probabilities: dict[str, float]
    confidence: float


class JudgmentNoulAnswer(TypedDict):
    type: Literal["noul"]
    noul: float


class JudgmentScoreAnswer(TypedDict):
    type: Literal["score"]
    score: float
    legend: dict[str, str]
    probabilities: dict[str, float]
    confidence: float


JudgmentAnswer = JudgmentChoiceAnswer | JudgmentNoulAnswer | JudgmentScoreAnswer


class JudgmentUsage(TypedDict):
    input_tokens: int
    output_tokens: int


class JudgmentEvidenceProvenance(TypedDict):
    evidence_id: str
    origin: Literal["caller_provided", "stored_document", "stored_tool_result"]
    source_id: int | None
    content_sha256: str
    independently_authenticated: Literal[False]


class JudgmentCoverage(TypedDict):
    claim_ids: list[str]
    evidence_ids: list[str]
    evidence_origin: Literal["caller_provided", "stored_sources", "mixed"]
    provenance: list[JudgmentEvidenceProvenance]


@dataclass
class JudgmentConnection:
    """Account-level TypeSafe connection metadata; the API key is write-only.

    ``connected`` means a customer key is stored, not that the provider has
    validated it. ``enabled`` reflects current service availability.
    """

    connected: bool
    enabled: bool
    funding_source: Literal["platform", "customer"]
    model: str
    updated_at: str | None

    @classmethod
    def from_dict(cls, data: dict) -> JudgmentConnection:
        return cls(
            connected=data["connected"],
            enabled=data["enabled"],
            funding_source=data["funding_source"],
            model=data["model"],
            updated_at=data.get("updated_at"),
        )


@dataclass
class Judgment:
    """Advisory result; coverage describes submitted inputs, not source authenticity.

    ``cost_usd`` estimates provider cost, not a debit from your m8tes balance.
    Customer-funded calls are billed by TypeSafe to the connected account.
    Successful results are retrievable for 30 days with ``client.judgments.get(id)``.
    """

    id: str
    model: str
    answers: dict[str, JudgmentAnswer]
    usage: JudgmentUsage
    latency_ms: int
    cost_usd: float
    rubric_version: str | None
    coverage: JudgmentCoverage | None
    funding_source: Literal["platform", "customer"] = "platform"

    @classmethod
    def from_dict(cls, data: dict) -> Judgment:
        return cls(
            id=data["id"],
            model=data["model"],
            answers=data["answers"],
            usage=data["usage"],
            latency_ms=data["latency_ms"],
            cost_usd=data["cost_usd"],
            rubric_version=data.get("rubric_version"),
            coverage=data.get("coverage"),
            funding_source=data.get("funding_source", "platform"),
        )


@dataclass
class HomeBriefState:
    """The Home Brief on screen (GET /home-brief): the newest version plus the live platform
    numbers its tiles bind to. ``brief`` is a plain dict
    (``{headline, scopes, tiles, sections, prefs}``) and ``None`` before the first write;
    ``version`` 0 means the account has no Brief yet."""

    version: int
    can_undo: bool
    bindings: dict
    brief: dict | None = None
    updated_at: str | None = None
    author_kind: str | None = None
    author_name: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> HomeBriefState:
        return cls(
            version=data["version"],
            can_undo=data["can_undo"],
            bindings=data["bindings"],
            brief=data.get("brief"),
            updated_at=data.get("updated_at"),
            author_kind=data.get("author_kind"),
            author_name=data.get("author_name"),
        )


@dataclass
class HomeBriefVersion:
    """One saved version of the Home Brief (GET /home-brief/versions)."""

    version: int
    author_kind: str
    created_at: str
    author_name: str | None = None
    note: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> HomeBriefVersion:
        return cls(
            version=data["version"],
            author_kind=data["author_kind"],
            created_at=data["created_at"],
            author_name=data.get("author_name"),
            note=data.get("note"),
        )

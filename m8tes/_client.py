"""M8tes developer SDK — Stripe-style client for the v2 API."""

from __future__ import annotations

import os

from ._exceptions import AuthenticationError
from ._http import DEFAULT_BASE_URL, HTTPClient
from ._resources import (
    Account,
    AgentRequests,
    Agents,
    AgentTemplates,
    Apps,
    Artifacts,
    AuditLogs,
    Auth,
    Billing,
    Bridges,
    BuiltInTools,
    Channels,
    Documents,
    FeedbackResource,
    GitHubApp,
    Groups,
    HomeBrief,
    Judgments,
    Keys,
    McpServers,
    Memories,
    ModelConnections,
    Models,
    Permissions,
    RemovedContextItems,
    Runs,
    Settings,
    Skills,
    Tasks,
    Teams,
    Triggers,
    Users,
    Value,
    Webhooks,
)


class M8tes:
    """Developer client for the m8tes v2 API.

    Usage:
        client = M8tes(api_key="m8_...")
        agent = client.agents.create(name="Bot", tools=["gmail"])
        for event in client.runs.create(agent_id=agent.id, message="Do X"):
            print(event.type, event.raw)
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: int = 300,
    ):
        api_key = api_key or os.environ.get("M8TES_API_KEY")
        base_url = base_url or os.environ.get("M8TES_BASE_URL") or DEFAULT_BASE_URL
        if not api_key:
            raise AuthenticationError(
                "No API key provided. Pass api_key= or set M8TES_API_KEY env var."
            )

        self.api_key = api_key
        self.base_url = base_url
        # Credential provenance, set by the CLI (cli/main.py) when it resolves a key
        # from the local credential store. Only the CLI's session-auth surface reads
        # it — a stored key may drive the profile's token refresh, an explicit or
        # env-supplied one may not. False for direct SDK use.
        self.api_key_from_profile = False
        self._http = HTTPClient(api_key=api_key, base_url=base_url, timeout=timeout)
        self.account = Account(self._http)
        self.auth = Auth(self._http)
        self.billing = Billing(self._http)
        self.audit_logs = AuditLogs(self._http)
        self.agents = Agents(self._http)
        self.teammates = self.agents  # permanent alias
        self.agent_templates = AgentTemplates(self._http)
        self.teammate_templates = self.agent_templates  # permanent alias
        self.bridges = Bridges(self._http)
        self.channels = Channels(self._http)
        self.artifacts = Artifacts(self._http)
        self.documents = Documents(self._http)
        self.groups = Groups(self._http)
        self.github_app = GitHubApp(self._http)
        self.runs = Runs(self._http)
        self.tasks = Tasks(self._http)
        self.teams = Teams(self._http)
        self.triggers = Triggers(self._http)
        self.apps = Apps(self._http)
        self.built_in_tools = BuiltInTools(self._http)
        self.mcp_servers = McpServers(self._http)
        self.feedback = FeedbackResource(self._http)
        self.agent_requests = AgentRequests(self._http)
        self.memories = Memories(self._http)
        self.removed_context = RemovedContextItems(self._http)
        self.models = Models(self._http)
        self.model_connections = ModelConnections(self._http)
        self.permissions = Permissions(self._http)
        self.skills = Skills(self._http)
        self.users = Users(self._http)
        self.value = Value(self._http)
        self.home_brief = HomeBrief(self._http)
        self.settings = Settings(self._http)
        self.judgments = Judgments(self._http)
        self.keys = Keys(self._http)
        self.webhooks = Webhooks(self._http)

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self._http._session.close()

    def __enter__(self) -> M8tes:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

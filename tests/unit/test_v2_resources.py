"""Tests for v2 SDK resource classes — verify correct HTTP calls and response parsing."""

from datetime import UTC, datetime
import json
from typing import ClassVar

import pytest
import responses

from m8tes._exceptions import NotFoundError, RunFailedError
from m8tes._http import HTTPClient
from m8tes._resources.apps import Apps
from m8tes._resources.artifacts import Artifacts
from m8tes._resources.audit_logs import AuditLogs
from m8tes._resources.bridges import Bridges
from m8tes._resources.channels import Channels
from m8tes._resources.documents import Documents
from m8tes._resources.groups import Groups
from m8tes._resources.memories import Memories
from m8tes._resources.model_connections import ModelConnections
from m8tes._resources.permissions import Permissions
from m8tes._resources.runs import Runs
from m8tes._resources.tasks import Tasks, TaskTriggers
from m8tes._resources.teammates import Teammates
from m8tes._resources.teams import Teams
from m8tes._resources.triggers import Triggers
from m8tes._resources.value import Value
from m8tes._resources.webhooks import Webhooks
from m8tes._streaming import RunStream
from m8tes._types import (
    App,
    AppConnectionDetails,
    AppConnectionInitiation,
    AppConnectionResult,
    AuditLog,
    ContinueStoppedRuns,
    ContinueStoppedSkipped,
    Model,
    PermissionMode,
    PermissionRequest,
    Run,
    RunCheck,
    RunFile,
    RunOutcome,
    RunShare,
    SyncPage,
    Task,
    TeamInvite,
    TeamInvitePreview,
    Teammate,
    TeammateWebhook,
    TeamMembership,
    TeamOrg,
    Trigger,
    TriggerLastRun,
)

BASE = "https://api.test/v2"


def test_model_preserves_authoritative_alias_resolution():
    model = Model.from_dict(
        {
            "id": "sonnet",
            "concrete_id": "claude-sonnet-5",
            "name": "Claude Sonnet 5",
            "description": "",
            "provider": "anthropic",
            "subscription_provider": "claude",
            "default": False,
            "runnable": False,
            "zdr_supported": True,
            "zdr": True,
            "zdr_providers": ["anthropic"],
            "retention_note": "no retention",
        }
    )
    assert model.id == "sonnet"
    assert model.subscription_provider == "claude"
    assert model.concrete_id == "claude-sonnet-5"
    assert model.runnable is False
    assert model.zdr_supported is True
    assert model.zdr_providers == ["anthropic"]


@pytest.fixture
def http():
    return HTTPClient(api_key="m8_test", base_url=BASE, timeout=5)


class TestValue:
    @responses.activate
    def test_value_lists_auto_paginate_with_limit_and_cursor(self, http):
        base_case = {
            "name": "protect expansion revenue",
            "goal": "Keep strong accounts renewing.",
            "status": "active",
            "measurement_model": {"source": "HubSpot"},
            "responsible_user_id": 1,
            "source_run_id": None,
            "user_id": None,
            "created_at": "2026-08-20T12:00:00Z",
            "updated_at": "2026-08-20T12:00:00Z",
        }
        responses.add(
            responses.GET,
            f"{BASE}/value/use-cases",
            json={"data": [{**base_case, "id": 12}], "has_more": True},
        )
        responses.add(
            responses.GET,
            f"{BASE}/value/use-cases",
            json={"data": [{**base_case, "id": 11}], "has_more": False},
        )
        rows = list(Value(http).list_use_cases(limit=1).auto_paging_iter())
        assert [row.id for row in rows] == [12, 11]
        assert responses.calls[0].request.params["limit"] == "1"
        assert responses.calls[1].request.params["starting_after"] == "12"

    @responses.activate
    def test_dynamic_use_case_and_observation_flow(self, http):
        use_case = {
            "id": 12,
            "name": "protect expansion revenue",
            "goal": "Keep strong accounts renewing.",
            "status": "active",
            "measurement_model": {"source": "HubSpot"},
            "responsible_user_id": 1,
            "source_run_id": 42,
            "user_id": "customer_123",
            "created_at": "2026-08-20T12:00:00Z",
            "updated_at": "2026-08-20T12:00:00Z",
        }
        observation = {
            "id": 9,
            "use_case_id": 12,
            "kind": "revenue_generated",
            "evidence_level": "attributed",
            "title": "Renewal closed",
            "amount_usd": "4200.00",
            "metric_name": "closed-won revenue",
            "metric_value": "4200",
            "metric_unit": "USD",
            "evidence": [{"source": "HubSpot", "record_id": "deal_42"}],
            "source_run_id": 42,
            "observed_at": "2026-08-20T12:00:00Z",
            "confirmation_status": "pending",
            "confirmed_by_user_id": None,
            "confirmed_at": None,
            "created_at": "2026-08-20T12:00:00Z",
            "updated_at": "2026-08-20T12:00:00Z",
        }
        responses.add(responses.POST, f"{BASE}/value/use-cases", json=use_case, status=201)
        responses.add(
            responses.POST,
            f"{BASE}/value/use-cases/12/runs",
            json={"linked_run_ids": [42]},
        )
        responses.add(
            responses.POST,
            f"{BASE}/value/use-cases/12/observations",
            json=observation,
            status=201,
        )
        responses.add(
            responses.POST,
            f"{BASE}/value/observations/9/confirm",
            json={**observation, "confirmation_status": "confirmed"},
        )

        value = Value(http)
        created = value.create_use_case(
            name=use_case["name"],
            goal=use_case["goal"],
            measurement_model=use_case["measurement_model"],
            source_run_id=42,
            user_id="customer_123",
        )
        assert created.measurement_model == {"source": "HubSpot"}
        assert value.link_runs(12, [42], user_id="customer_123") == [42]
        recorded = value.create_observation(
            12,
            kind="revenue_generated",
            evidence_level="attributed",
            title="Renewal closed",
            amount_usd="4200.00",
            observed_at="2026-08-20T12:00:00Z",
            evidence=[{"source": "HubSpot", "record_id": "deal_42"}],
            user_id="customer_123",
        )
        assert recorded.confirmation_status == "pending"
        assert (
            value.confirm_observation(9, "confirmed", user_id="customer_123").confirmation_status
            == "confirmed"
        )
        assert responses.calls[0].request.body is not None
        assert responses.calls[1].request.params.get("user_id") == "customer_123"

    @responses.activate
    def test_report_parsing(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/value/report",
            json={
                "start_date": "2026-08-01",
                "end_date": "2026-08-31",
                "metered_cost_usd": "100.00",
                "attributed_cost_usd": "80.00",
                "shared_cost_usd": "10.00",
                "unattributed_cost_usd": "10.00",
                "verified_value_usd": "4200.00",
                "pending_value_usd": "0",
                "verified_value_by_kind": {"revenue_generated": "4200.00"},
                "pending_value_by_kind": {"revenue_generated": "0"},
                "benefit_cost_multiple": "42",
                "roi": "41",
                "use_cases": [],
            },
        )
        report = Value(http).report(start_date="2026-08-01", end_date="2026-08-31")
        assert report.verified_value_usd == "4200.00"
        assert report.verified_value_by_kind["revenue_generated"] == "4200.00"
        assert report.roi == "41"

    def test_rejects_money_on_unquantified_observation(self, http):
        with pytest.raises(ValueError, match="amount_usd"):
            Value(http).create_observation(
                12,
                kind="operational",
                evidence_level="unquantified",
                title="Every urgent ticket reviewed",
                amount_usd="50",
                observed_at="2026-08-20T12:00:00Z",
            )

    def test_rejects_money_without_source_evidence(self, http):
        with pytest.raises(ValueError, match="evidence"):
            Value(http).create_observation(
                12,
                kind="cash_saved",
                evidence_level="measured",
                title="Cash saved with no source",
                amount_usd="50",
                observed_at="2026-08-20T12:00:00Z",
            )

    def test_rejects_unquantified_outcome_without_source_evidence(self, http):
        with pytest.raises(ValueError, match="evidence"):
            Value(http).create_observation(
                12,
                kind="operational",
                evidence_level="unquantified",
                title="Every urgent ticket reviewed",
                observed_at="2026-08-20T12:00:00Z",
            )


class TestModelConnections:
    @responses.activate
    def test_list_reads_each_plans_state(self, http):
        state = {
            "reopens_at": "2026-11-13T01:00:00Z",
            "reopens_source": "stated_window",
            "last_refused_at": "2026-11-12T09:33:00Z",
            "last_refused_reason": "model_unavailable",
            "last_refused_model": "gpt-6.1-sol",
            "refusals_14d": 3,
            "last_served_run_at": None,
            "windows": [
                {
                    "kind": "five_hour",
                    "used": 0.25,
                    "resets_at": "2026-11-12T16:00:00Z",
                    "observed_at": "2026-11-12T12:00:00Z",
                }
            ],
        }
        responses.add(
            responses.GET,
            f"{BASE}/model-connections/",
            json={
                "data": [
                    {
                        "provider": "openai",
                        "display_name": "OpenAI / Codex",
                        "connected": True,
                        "is_default": False,
                        "accounts": [
                            {"id": 4, "status": "active", "state": state},
                            {"id": 5, "status": "active", "state": None},
                            {"id": 6, "status": "active"},
                        ],
                    }
                ],
                "has_more": False,
            },
        )

        [connection] = ModelConnections(http).list()

        first, second, third = connection.accounts
        assert first.state is not None
        assert first.state.reopens_at == "2026-11-13T01:00:00Z"
        assert first.state.reopens_source == "stated_window"
        assert first.state.last_refused_reason == "model_unavailable"
        assert first.state.last_refused_model == "gpt-6.1-sol"
        assert first.state.refusals_14d == 3
        assert first.state.last_served_run_at is None
        assert len(first.state.windows) == 1
        assert first.state.windows[0].kind == "five_hour"
        assert first.state.windows[0].used == 0.25
        assert first.state.windows[0].resets_at == "2026-11-12T16:00:00Z"
        assert second.state is None and third.state is None

    def test_a_state_with_nothing_in_it_reads_as_not_known(self):
        from m8tes import ModelConnectionPlanState

        state = ModelConnectionPlanState.from_dict({})

        assert state == ModelConnectionPlanState()
        assert state.refusals_14d == 0 and state.reopens_at is None
        assert state.windows == []

    def test_a_window_that_is_not_a_reading_is_left_out(self):
        from m8tes import ModelConnectionPlanState

        state = ModelConnectionPlanState.from_dict(
            {
                "windows": [
                    {
                        "kind": "five_hour",
                        "used": 0.25,
                        "resets_at": "2026-11-12T16:00:00Z",
                        "observed_at": "2026-11-12T12:00:00Z",
                    },
                    "nope",
                    {"kind": 3},
                    {
                        "kind": "seven_day",
                        "used": True,
                        "resets_at": "2026-11-19T12:00:00Z",
                        "observed_at": "2026-11-12T12:00:00Z",
                    },
                    {"kind": "seven_day", "used": 0.5, "resets_at": "2026-11-19T12:00:00Z"},
                ]
            }
        )

        assert len(state.windows) == 1
        assert state.windows[0].kind == "five_hour"

    @responses.activate
    def test_list_authorize_poll_cancel_and_disconnect(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/model-connections/",
            json={"data": [], "has_more": False},
        )
        authorization = {
            "provider": "openai",
            "state": "opaque-state",
            "status": "pending",
            "authorization_url": "https://auth.openai.com/codex/device",
            "user_code": "ABCD-EFGH",
            "interval_seconds": 5,
        }
        responses.add(
            responses.POST,
            f"{BASE}/model-connections/openai/authorizations",
            json=authorization,
        )
        responses.add(
            responses.GET,
            f"{BASE}/model-connections/openai/authorizations/opaque-state",
            json={
                "provider": "openai",
                "state": "opaque-state",
                "status": "connected",
            },
        )
        responses.add(
            responses.POST,
            f"{BASE}/model-connections/gemini/authorizations/opaque-state",
            json={
                "provider": "gemini",
                "state": "opaque-state",
                "status": "connected",
            },
        )
        responses.add(
            responses.DELETE,
            f"{BASE}/model-connections/openai/authorizations/opaque-state",
            status=204,
        )
        responses.add(
            responses.DELETE,
            f"{BASE}/model-connections/claude",
            json={
                "provider": "claude",
                "display_name": "Claude",
                "connected": False,
            },
        )
        resource = ModelConnections(http)

        assert resource.list().data == []
        started = resource.authorize("openai")
        completed = resource.authorization_status("openai", started.state)
        pasted = resource.complete_authorization("gemini", started.state, code="pasted-google-code")
        resource.cancel_authorization("openai", started.state)
        disconnected = resource.disconnect("claude")

        assert started.user_code == "ABCD-EFGH"
        assert completed.status == "connected"
        assert pasted.status == "connected"
        assert disconnected.connected is False
        assert responses.calls[1].request.body in (None, b"", "")
        assert b"pasted-google-code" in (responses.calls[3].request.body or b"")

    @responses.activate
    def test_disconnect_account_targets_one_account_and_parses_siblings(self, http):
        responses.add(
            responses.DELETE,
            f"{BASE}/model-connections/claude/accounts/7",
            json={
                "provider": "claude",
                "display_name": "Claude",
                "connected": True,
                "accounts": [
                    {"id": 9, "status": "active", "account_email": "b@example.com"},
                ],
            },
        )

        connection = ModelConnections(http).disconnect_account("claude", 7)

        assert connection.connected is True
        assert [(a.id, a.account_email) for a in connection.accounts] == [(9, "b@example.com")]

    @responses.activate
    @pytest.mark.parametrize("model", ["sonnet", None])
    def test_set_provider_default_model(self, http, model):
        responses.add(
            responses.PATCH,
            f"{BASE}/model-connections/claude/default-model",
            json={
                "provider": "claude",
                "display_name": "Claude",
                "connected": True,
                "is_default": False,
                "default_model": "claude-sonnet-4-6" if model else None,
                "resolved_default_model": "claude-sonnet-4-6" if model else "claude-opus-5-5",
                "provider_default_model": "claude-opus-5-5",
            },
        )
        result = ModelConnections(http).set_default_model("claude", model=model)
        assert json.loads(responses.calls[0].request.body) == {"model": model}
        assert result.default_model == ("claude-sonnet-4-6" if model else None)
        assert result.resolved_default_model == (
            "claude-sonnet-4-6" if model else "claude-opus-5-5"
        )
        assert result.provider_default_model == "claude-opus-5-5"
        assert not result.is_default

    @responses.activate
    def test_apply_default(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/model-connections/claude/apply-default",
            json={
                "provider": "claude",
                "model": "claude-opus-5",
                "affected_mate_count": 2,
            },
        )
        result = ModelConnections(http).apply_default("claude")
        assert result.provider == "claude"
        assert result.model == "claude-opus-5"
        assert result.affected_mate_count == 2

    @responses.activate
    def test_clear_default(self, http):
        responses.add(
            responses.DELETE,
            f"{BASE}/model-connections/preferred-default",
            json={"cleared": True},
        )
        assert ModelConnections(http).clear_default() is True

    @responses.activate
    @pytest.mark.parametrize("choice", ["auto", "m8tes", "openai"])
    def test_get_default(self, http, choice):
        responses.add(responses.GET, f"{BASE}/model-connections/default", json={"default": choice})
        assert ModelConnections(http).get_default() == choice

    @responses.activate
    def test_use_m8tes_applies_the_m8tes_default(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/model-connections/m8tes/apply-default",
            json={"provider": "m8tes", "model": "gpt-6.1-sol", "affected_mate_count": 3},
        )
        result = ModelConnections(http).use_m8tes()
        assert result.provider == "m8tes"
        assert result.affected_mate_count == 3


# ── Teammates ────────────────────────────────────────────────────────


class TestTeammates:
    @responses.activate
    def test_create(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/",
            json={
                "id": 1,
                "name": "Bot",
                "default_permission_mode": "autonomous",
                "status": "enabled",
                "tools": [],
                "can_manage": True,
                "can_execute": False,
                "can_share": True,
                "created_at": "",
                "updated_at": "",
            },
            status=201,
        )
        t = Teammates(http).create(name="Bot")
        assert isinstance(t, Teammate)
        assert t.id == 1
        assert t.can_manage is True
        assert t.can_execute is False
        assert t.can_share is True
        body = json.loads(responses.calls[0].request.body)
        assert body == {"name": "Bot"}

    @responses.activate
    def test_create_with_all_fields(self, http):
        responses.add(responses.POST, f"{BASE}/agents/", json={"id": 2, "name": "Full"}, status=201)
        Teammates(http).create(
            name="Full",
            tools=["gmail"],
            instructions="Help",
            role="support",
            goals="Resolve",
            user_id="u_1",
            metadata={"k": "v"},
            allowed_senders=["@acme.com"],
            default_permission_mode="approval",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["tools"] == ["gmail"]
        assert body["allowed_senders"] == ["@acme.com"]
        assert body["default_permission_mode"] == "approval"

    @responses.activate
    def test_create_with_model(self, http):
        responses.add(responses.POST, f"{BASE}/agents/", json={"id": 4, "name": "M"}, status=201)
        Teammates(http).create(name="M", model="sonnet")
        body = json.loads(responses.calls[0].request.body)
        assert body["model"] == "sonnet"

    @responses.activate
    def test_create_with_imessage_fields(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/",
            json={
                "id": 3,
                "name": "Messages Bot",
                "inbound_imessage_enabled": True,
                "imessage_chat_guid": "iMessage;-;+15551231234",
            },
            status=201,
        )
        teammate = Teammates(http).create(
            name="Messages Bot",
            inbound_imessage_enabled=True,
            imessage_chat_guid="iMessage;-;+15551231234",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["inbound_imessage_enabled"] is True
        assert body["imessage_chat_guid"] == "iMessage;-;+15551231234"
        assert teammate.inbound_imessage_enabled is True
        assert teammate.imessage_chat_guid == "iMessage;-;+15551231234"

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/agents/",
            json={"data": [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}], "has_more": False},
        )
        result = Teammates(http).list()
        assert isinstance(result, SyncPage)
        assert len(result.data) == 2
        assert all(isinstance(t, Teammate) for t in result.data)
        assert result.has_more is False

    @responses.activate
    def test_list_with_user_id(self, http):
        responses.add(responses.GET, f"{BASE}/agents/", json={"data": [], "has_more": False})
        Teammates(http).list(user_id="u_1")
        assert "user_id=u_1" in responses.calls[0].request.url

    @responses.activate
    def test_get(self, http):
        responses.add(responses.GET, f"{BASE}/agents/42", json={"id": 42, "name": "Bot"})
        t = Teammates(http).get(42)
        assert t.id == 42

    @responses.activate
    def test_get_forwards_user_id(self, http):
        responses.add(responses.GET, f"{BASE}/agents/42", json={"id": 42, "name": "Bot"})
        Teammates(http).get(42, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_update_and_delete_forward_user_id(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "N"})
        responses.add(responses.DELETE, f"{BASE}/agents/1", status=204)
        Teammates(http).update(1, user_id="alice", name="N")
        assert responses.calls[0].request.params.get("user_id") == "alice"
        Teammates(http).delete(1, user_id="alice")
        assert responses.calls[1].request.params.get("user_id") == "alice"

    @responses.activate
    def test_update(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "New"})
        t = Teammates(http).update(1, name="New")
        assert t.name == "New"

    @responses.activate
    def test_update_visibility(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/agents/1",
            json={"id": 1, "name": "Shared", "visibility": "organization"},
        )
        teammate = Teammates(http).update(1, visibility="organization")
        assert teammate.visibility == "organization"
        assert json.loads(responses.calls[0].request.body) == {"visibility": "organization"}

    @responses.activate
    def test_disable_and_enable(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/disable",
            json={"id": 1, "name": "Bot", "status": "disabled"},
        )
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/enable",
            json={"id": 1, "name": "Bot", "status": "enabled"},
        )
        assert Teammates(http).disable(1).status == "disabled"
        assert Teammates(http).enable(1).status == "enabled"

    @responses.activate
    def test_unarchive(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/unarchive",
            json={"id": 1, "name": "Bot", "status": "disabled"},
        )
        assert Teammates(http).unarchive(1).status == "disabled"

    @responses.activate
    def test_unarchive_forwards_user_id(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/unarchive",
            json={"id": 1, "name": "Bot", "status": "disabled"},
        )
        Teammates(http).unarchive(1, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_list_include_archived(self, http):
        responses.add(responses.GET, f"{BASE}/agents/", json={"data": [], "has_more": False})
        Teammates(http).list(include_archived=True)
        assert responses.calls[0].request.params.get("include_archived") == "true"

    @responses.activate
    def test_list_default_omits_include_archived(self, http):
        responses.add(responses.GET, f"{BASE}/agents/", json={"data": [], "has_more": False})
        Teammates(http).list()
        assert "include_archived" not in responses.calls[0].request.params

    @responses.activate
    def test_update_display_order(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "Bot"})
        Teammates(http).update(1, display_order=3)
        body = json.loads(responses.calls[0].request.body)
        assert body == {"display_order": 3}

    @responses.activate
    def test_update_display_order_zero_is_sent(self, http):
        """0 is the top position the scheme actually produces — a truthiness guard
        (`if display_order:`) would silently drop the most common write."""
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "Bot"})
        Teammates(http).update(1, display_order=0)
        body = json.loads(responses.calls[0].request.body)
        assert body == {"display_order": 0}

    @responses.activate
    def test_update_display_order_explicit_none_clears(self, http):
        """None sends JSON null (clears the position); omitting sends nothing."""
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "Bot"})
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "Bot"})
        Teammates(http).update(1, display_order=None)
        assert json.loads(responses.calls[0].request.body) == {"display_order": None}
        Teammates(http).update(1, name="Bot")
        assert "display_order" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_list_include_archived_carries_to_next_page(self, http):
        """Pagination must keep the flag: page 2 losing include_archived silently
        drops archived agents from every roster past 20 rows."""
        responses.add(
            responses.GET,
            f"{BASE}/agents/",
            json={"data": [{"id": 1, "name": "A"}], "has_more": True},
        )
        responses.add(responses.GET, f"{BASE}/agents/", json={"data": [], "has_more": False})
        list(Teammates(http).list(include_archived=True).auto_paging_iter())
        assert responses.calls[1].request.params.get("include_archived") == "true"

    @responses.activate
    def test_display_order_parsed_from_response(self, http):
        responses.add(
            responses.GET, f"{BASE}/agents/42", json={"id": 42, "name": "Bot", "display_order": 7}
        )
        assert Teammates(http).get(42).display_order == 7

    @responses.activate
    def test_update_sends_only_provided_fields(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "X"})
        Teammates(http).update(
            1,
            name="X",
            tools=["gmail"],
            allowed_senders=["@a.com"],
            default_permission_mode="plan",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body == {
            "name": "X",
            "tools": ["gmail"],
            "allowed_senders": ["@a.com"],
            "default_permission_mode": "plan",
        }

    @responses.activate
    def test_update_with_model_sends_only_model(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "X"})
        Teammates(http).update(1, model="sonnet")
        body = json.loads(responses.calls[0].request.body)
        assert body == {"model": "sonnet"}

    @responses.activate
    def test_update_model_explicit_none_sends_null_to_clear(self, http):
        """model=None must send JSON null — the documented clear-to-platform-default.

        Deliberately unlike other optional fields (omit-if-None): the v2 contract
        makes null a meaningful model state (D4).
        """
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "X"})
        Teammates(http).update(1, model=None)
        body = json.loads(responses.calls[0].request.body)
        assert body == {"model": None}

    @responses.activate
    def test_update_without_model_omits_the_key(self, http):
        responses.add(responses.PATCH, f"{BASE}/agents/1", json={"id": 1, "name": "X"})
        Teammates(http).update(1, name="X")
        body = json.loads(responses.calls[0].request.body)
        assert "model" not in body

    @responses.activate
    def test_update_can_set_imessage_fields(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/agents/1",
            json={
                "id": 1,
                "name": "Bot",
                "inbound_imessage_enabled": True,
                "imessage_chat_guid": "iMessage;-;+15551231234",
            },
        )
        teammate = Teammates(http).update(
            1,
            inbound_imessage_enabled=True,
            imessage_chat_guid="iMessage;-;+15551231234",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body == {
            "inbound_imessage_enabled": True,
            "imessage_chat_guid": "iMessage;-;+15551231234",
        }
        assert teammate.inbound_imessage_enabled is True
        assert teammate.imessage_chat_guid == "iMessage;-;+15551231234"

    @responses.activate
    def test_delete(self, http):
        responses.add(responses.DELETE, f"{BASE}/agents/1", status=204)
        Teammates(http).delete(1)
        assert responses.calls[0].request.method == "DELETE"

    @responses.activate
    def test_enable_webhook(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/webhook",
            json={"enabled": True, "url": "https://api.m8tes.ai/api/v1/webhooks/mates/1/tok_abc"},
            status=201,
        )
        result = Teammates(http).enable_webhook(1)
        assert isinstance(result, TeammateWebhook)
        assert result.enabled is True
        assert "tok_abc" in result.url

    @responses.activate
    def test_disable_webhook(self, http):
        responses.add(responses.DELETE, f"{BASE}/agents/1/webhook", status=204)
        Teammates(http).disable_webhook(1)
        assert responses.calls[0].request.method == "DELETE"

    @responses.activate
    def test_set_webhook_enabled(self, http):
        """PATCH pauses/resumes without rotating the token — the URL survives.

        Asserts the VERB as well as the body: routed to POST this would still return an
        enabled=False-shaped object in a mock while minting a new token against the real
        API, which is the failure this method exists to avoid.
        """
        responses.add(
            responses.PATCH,
            f"{BASE}/agents/1/webhook",
            json={
                "enabled": False,
                "url": "https://api.m8tes.ai/api/v1/webhooks/mates/1/whk_ab****",
            },
        )
        result = Teammates(http).set_webhook_enabled(1, enabled=False)
        assert isinstance(result, TeammateWebhook)
        assert result.enabled is False
        assert responses.calls[0].request.method == "PATCH"
        assert json.loads(responses.calls[0].request.body) == {"enabled": False}

    @responses.activate
    def test_enable_webhook_not_found(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/999/webhook",
            json={"error": {"message": "Teammate not found"}},
            status=404,
        )
        with pytest.raises(NotFoundError):
            Teammates(http).enable_webhook(999)

    @responses.activate
    def test_enable_email_inbox(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/email-inbox",
            json={"enabled": True, "address": "abc123@notifications.m8tes.ai"},
            status=201,
        )
        from m8tes._types import EmailInbox

        result = Teammates(http).enable_email_inbox(1)
        assert isinstance(result, EmailInbox)
        assert result.enabled is True
        assert result.address == "abc123@notifications.m8tes.ai"

    @responses.activate
    def test_create_slack_channel(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/1/slack-channel",
            json={"team_id": "T1", "channel_id": "G1", "name": "m8tes-ppc", "created": True},
            status=201,
        )
        from m8tes._types import SlackHomeChannel

        result = Teammates(http).create_slack_channel(1)
        assert result == SlackHomeChannel(
            team_id="T1", channel_id="G1", created=True, name="m8tes-ppc"
        )

    @responses.activate
    def test_disable_email_inbox(self, http):
        responses.add(responses.DELETE, f"{BASE}/agents/1/email-inbox", status=204)
        Teammates(http).disable_email_inbox(1)
        assert responses.calls[0].request.method == "DELETE"


# ── Runs ─────────────────────────────────────────────────────────────


class TestAuditLogs:
    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/audit-logs/",
            json={
                "data": [
                    {
                        "id": 1,
                        "method": "POST",
                        "path": "/api/v2/runs",
                        "status_code": 200,
                        "duration_ms": 45,
                        "action": "create",
                        "resource_type": "run",
                        "resource_id": None,
                        "api_key_prefix": "m8_test_pref",
                        "created_at": "2026-03-05T10:00:00Z",
                    }
                ],
                "has_more": False,
            },
        )
        page = AuditLogs(http).list()
        assert isinstance(page, SyncPage)
        assert len(page.data) == 1
        assert isinstance(page.data[0], AuditLog)
        assert page.data[0].resource_type == "run"

    @responses.activate
    def test_list_with_filters(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/audit-logs/",
            json={"data": [], "has_more": False},
        )
        AuditLogs(http).list(
            action="create",
            resource_type="run",
            method="post",
            status_code=201,
            auth="api_key",
            limit=10,
            starting_after=5,
        )
        url = responses.calls[0].request.url
        assert "action=create" in url
        assert "resource_type=run" in url
        assert "method=POST" in url
        assert "status_code=201" in url
        assert "auth=api_key" in url
        assert "limit=10" in url
        assert "starting_after=5" in url

    @responses.activate
    def test_auth_filter_is_omitted_when_not_set(self, http):
        """Default must stay server-side `all` — the SDK must not pin a client default."""
        responses.add(responses.GET, f"{BASE}/audit-logs/", json={"data": [], "has_more": False})
        AuditLogs(http).list()
        assert "auth=" not in responses.calls[0].request.url

    @responses.activate
    def test_auth_filter_survives_pagination(self, http):
        """Page 2 must carry the filter — otherwise it silently widens to every row.

        auto_paging_iter re-issues the request through `_fetch_next`; a filter that is
        threaded into the first call only would leak dashboard rows from page 2 on.
        """
        row = {
            "id": 1,
            "method": "GET",
            "path": "/api/v2/runs",
            "status_code": 200,
            "duration_ms": 5,
            "action": "list",
            "resource_type": "run",
            "resource_id": None,
            "api_key_prefix": "m8_test_pref",
            "created_at": "2026-03-05T10:00:00Z",
        }
        responses.add(responses.GET, f"{BASE}/audit-logs/", json={"data": [row], "has_more": True})
        responses.add(responses.GET, f"{BASE}/audit-logs/", json={"data": [], "has_more": False})
        list(AuditLogs(http).list(auth="api_key", limit=1).auto_paging_iter())
        assert len(responses.calls) == 2
        assert "auth=api_key" in responses.calls[1].request.url


class TestRuns:
    @responses.activate
    def test_list_sort_reaches_the_wire_and_survives_pagination(self, http):
        """`sort=priority` must ride BOTH the first request and every auto-paged one:
        a pager that drops it silently reverts page 2 to `created` order."""
        run = {"id": 2, "status": "completed", "created_at": ""}
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [run], "has_more": True})
        responses.add(
            responses.GET, f"{BASE}/runs/", json={"data": [{**run, "id": 1}], "has_more": False}
        )
        ids = [r.id for r in Runs(http).list(sort="priority").auto_paging_iter()]
        assert ids == [2, 1]
        assert responses.calls[0].request.params["sort"] == "priority"
        assert responses.calls[1].request.params["sort"] == "priority"
        assert responses.calls[1].request.params["starting_after"] == "2"

    @responses.activate
    def test_list_omits_sort_by_default(self, http):
        """Default stays server-side `created` — the SDK must not pin a client default."""
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        assert "sort" not in responses.calls[0].request.params

    @responses.activate
    def test_check(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/check",
            json={
                "total_count": 7,
                "latest_run_id": 42,
                "awaiting_count": 1,
                "latest_change_at": "2026-08-08T12:00:00Z",
                "roster_count": 3,
                "roster_change_at": "2026-08-08T11:00:00Z",
                "teams_count": 2,
                "teams_change_at": "2026-08-08T10:00:00Z",
            },
        )
        result = Runs(http).check(user_id="alice")
        assert isinstance(result, RunCheck)
        assert result.total_count == 7
        assert result.latest_run_id == 42
        # The roster/Teams fields are what let a client skip re-listing the roster on
        # every poll; without these asserts, dropping them from `from_dict` is invisible.
        assert result.roster_count == 3
        assert result.roster_change_at == "2026-08-08T11:00:00Z"
        assert result.teams_count == 2
        assert result.teams_change_at == "2026-08-08T10:00:00Z"
        assert result.awaiting_count == 1
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_check_empty_account(self, http):
        responses.add(responses.GET, f"{BASE}/runs/check", json={"total_count": 0})
        result = Runs(http).check()
        assert result.latest_run_id is None
        # An older server omits the newer fields entirely; the client must not explode.
        assert result.roster_count == 0
        assert result.roster_change_at is None
        assert result.teams_count == 0
        assert result.awaiting_count == 0
        assert result.latest_change_at is None

    @responses.activate
    def test_continue_stopped_sends_an_empty_body_for_every_run_and_parses_the_answer(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/continue-stopped",
            json={
                "started": [11, 12],
                "waiting": [13],
                "skipped": [],
                "plans_connected": 2,
                "plans_open": 1,
                "next_plan_opens_at": None,
            },
        )

        result = Runs(http).continue_stopped()

        assert isinstance(result, ContinueStoppedRuns)
        call = responses.calls[0].request
        assert (call.method, call.url) == ("POST", f"{BASE}/runs/continue-stopped")
        assert json.loads(call.body) == {}
        # The server ignores the header, so the SDK does not mint one per call (reply does).
        assert "Idempotency-Key" not in call.headers
        assert (result.started, result.waiting, result.skipped) == ([11, 12], [13], [])
        assert (result.plans_connected, result.plans_open) == (2, 1)
        assert result.next_plan_opens_at is None

    @responses.activate
    def test_continue_stopped_names_runs_and_reads_each_reason(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/continue-stopped",
            json={
                "started": [],
                "waiting": [3, 1],
                "skipped": [
                    {"run_id": 9, "reason": "archived"},
                    {"run_id": 8, "reason": "not_found"},
                ],
                "plans_connected": 1,
                "plans_open": 0,
                "next_plan_opens_at": "2026-11-12T18:10:00Z",
            },
        )

        result = Runs(http).continue_stopped(run_ids=(3, 1, 9, 8))

        assert json.loads(responses.calls[0].request.body) == {"run_ids": [3, 1, 9, 8]}
        assert result.waiting == [3, 1]
        assert result.skipped == [
            ContinueStoppedSkipped(run_id=9, reason="archived"),
            ContinueStoppedSkipped(run_id=8, reason="not_found"),
        ]
        assert result.next_plan_opens_at == "2026-11-12T18:10:00Z"

    @responses.activate
    def test_continue_stopped_with_an_empty_list_asks_for_nothing_not_everything(self, http):
        """[] and None differ on the wire: the server reads a missing field as 'every run'."""
        responses.add(
            responses.POST,
            f"{BASE}/runs/continue-stopped",
            json={
                "started": [],
                "waiting": [],
                "skipped": [],
                "plans_connected": 0,
                "plans_open": 0,
            },
        )

        Runs(http).continue_stopped(run_ids=[])

        assert json.loads(responses.calls[0].request.body) == {"run_ids": []}

    @responses.activate
    def test_share_and_unshare(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/share",
            json={
                "share_token": "shr_abc",
                "share_url": "https://www.m8tes.ai/shared/runs/shr_abc",
            },
        )
        responses.add(responses.DELETE, f"{BASE}/runs/42/share", status=204)
        share = Runs(http).share(42)
        assert isinstance(share, RunShare)
        assert share.share_token == "shr_abc"
        assert share.share_url.endswith("/shr_abc")
        Runs(http).unshare(42)
        assert responses.calls[1].request.method == "DELETE"

    @responses.activate
    def test_archive(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/archive",
            json={"id": 42, "status": "completed", "archived": True},
        )
        result = Runs(http).archive(42)
        assert isinstance(result, Run)
        assert result.id == 42

    @responses.activate
    def test_unarchive(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/unarchive",
            json={"id": 42, "status": "completed", "archived": False},
        )
        result = Runs(http).unarchive(42)
        assert isinstance(result, Run)
        assert result.id == 42
        assert result.archived is False

    @responses.activate
    def test_mark_viewed(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/view",
            json={
                "id": 42,
                "status": "completed",
                "last_viewed_at": "2026-08-19T12:00:00Z",
            },
        )
        result = Runs(http).mark_viewed(42)
        assert isinstance(result, Run)
        assert result.id == 42
        assert result.last_viewed_at is not None

    @responses.activate
    def test_mark_viewed_forwards_user_id(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/view",
            json={"id": 42, "status": "completed", "last_viewed_at": "2026-08-19T12:00:00Z"},
        )
        Runs(http).mark_viewed(42, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_wake_posts_to_the_run_and_returns_nothing(self, http):
        responses.add(responses.POST, f"{BASE}/runs/42/wake", status=204)
        assert Runs(http).wake(42) is None
        assert len(responses.calls) == 1
        assert "user_id" not in responses.calls[0].request.params

    @responses.activate
    def test_wake_forwards_user_id(self, http):
        responses.add(responses.POST, f"{BASE}/runs/42/wake", status=204)
        Runs(http).wake(42, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_desktop_live(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/desktop",
            body="live",
            content_type="text/plain",
        )
        assert Runs(http).desktop(42) == "live"

    @responses.activate
    def test_desktop_ended(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/desktop",
            body="This computer session has ended.",
            content_type="text/plain",
        )
        assert Runs(http).desktop(42) == "This computer session has ended."

    @responses.activate
    def test_desktop_ticket_live(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/desktop-ticket",
            json={"ticket": "1.2.abc"},
        )
        assert Runs(http).desktop_ticket(42) == {"ticket": "1.2.abc"}

    @responses.activate
    def test_desktop_ticket_ended(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/desktop-ticket",
            body="This computer session has ended.",
            content_type="text/plain",
        )
        assert Runs(http).desktop_ticket(42) == "This computer session has ended."

    @responses.activate
    def test_create_streaming(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            body="data: {}\n\n",
            status=200,
            content_type="text/event-stream",
        )
        result = Runs(http).create(message="Do X")
        assert isinstance(result, RunStream)
        result._response.close()

    @responses.activate
    def test_stream_join(self, http):
        """runs.stream(run_id) GETs the join endpoint and returns a RunStream (M4)."""
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/stream",
            body="data: {}\n\n",
            status=200,
            content_type="text/event-stream",
        )
        result = Runs(http).stream(42)
        assert isinstance(result, RunStream)
        assert responses.calls[0].request.url == f"{BASE}/runs/42/stream"
        result._response.close()

    @responses.activate
    def test_stream_join_sends_the_last_frame_id_it_applied(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/stream",
            body="data: {}\n\n",
            status=200,
            content_type="text/event-stream",
        )
        Runs(http).stream(42, after_id="1a2b3c4d-7")._response.close()
        Runs(http).stream(42)._response.close()
        assert responses.calls[0].request.url == f"{BASE}/runs/42/stream?after_id=1a2b3c4d-7"
        assert "after_id" not in responses.calls[1].request.url

    @responses.activate
    def test_create_non_streaming(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            json={"id": 1, "status": "running"},
        )
        result = Runs(http).create(message="Do X", stream=False)
        assert isinstance(result, Run)
        assert result.id == 1

    @responses.activate
    def test_create_sends_email_notifications_only_when_asked(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, email_notifications=True)
        assert json.loads(responses.calls[0].request.body)["email_notifications"] is True
        Runs(http).create(message="Do X", stream=False)
        assert "email_notifications" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_start_first_session_uses_dedicated_provenance_endpoint(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/first-session",
            json={"id": 73, "status": "running"},
        )

        result = Runs(http).start_first_session(
            agent_id=7,
            stream=False,
            permission_mode="approval",
            idempotency_key="welcome-7",
        )

        assert isinstance(result, Run)
        assert result.id == 73
        assert json.loads(responses.calls[0].request.body) == {
            "teammate_id": 7,
            "stream": False,
            "permission_mode": "approval",
        }
        assert responses.calls[0].request.headers["Idempotency-Key"] == "welcome-7"

    @responses.activate
    def test_create_with_all_fields(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1})
        Runs(http).create(
            message="Do",
            teammate_id=1,
            tools=["slack"],
            stream=False,
            name="Bot",
            instructions="Help",
            user_id="u_1",
            metadata={"k": "v"},
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["teammate_id"] == 1
        assert body["stream"] is False

    @responses.activate
    def test_create_can_disable_task_setup_tools(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, task_setup_tools=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["task_setup_tools"] is False

    @responses.activate
    def test_create_can_disable_feedback(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, feedback=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["feedback"] is False

    @responses.activate
    def test_create_with_model(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 2, "status": "running"})
        Runs(http).create(message="Do X", stream=False, model="opus")
        assert json.loads(responses.calls[0].request.body)["model"] == "opus"
        Runs(http).create(message="Do X", stream=False)
        assert "model" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_create_and_reply_forward_skill(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        Runs(http).create(message="Go", stream=False, skill="make-skill")
        assert json.loads(responses.calls[0].request.body)["skill"] == "make-skill"
        Runs(http).reply(1, message="Again", stream=False, skill="cut-wasted-spend")
        assert json.loads(responses.calls[1].request.body)["skill"] == "cut-wasted-spend"

    @responses.activate
    def test_create_accepts_permission_mode_enum(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(
            message="Do X",
            stream=False,
            human_in_the_loop=True,
            permission_mode=PermissionMode.APPROVAL,
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["permission_mode"] == "approval"

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}, {"id": 2}], "has_more": False},
        )
        result = Runs(http).list()
        assert len(result.data) == 2

    @responses.activate
    def test_list_hide_seen_rides_the_wire(self, http):
        """Hide seen is sent as a lowercase boolean, so the server leaves seen runs out of the page."""
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(hide_seen=True)
        assert responses.calls[0].request.params.get("hide_seen") == "true"

    @responses.activate
    def test_list_exclude_platform_runs(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(exclude_platform_runs=True)
        assert responses.calls[0].request.params.get("exclude_platform_runs") == "true"

    @responses.activate
    def test_list_exclude_platform_runs_false_is_explicit(self, http):
        """Three-state like the TS SDK: an explicit False rides the wire as \"false\"."""
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(exclude_platform_runs=False)
        assert responses.calls[0].request.params.get("exclude_platform_runs") == "false"

    @responses.activate
    def test_list_default_omits_exclude_platform_runs(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        assert "exclude_platform_runs" not in responses.calls[0].request.params

    @responses.activate
    def test_list_archived_only(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(archived="only")
        assert responses.calls[0].request.params.get("archived") == "only"

    @responses.activate
    def test_list_default_omits_archived(self, http):
        """Omitted, not sent as ``exclude``: the server owns the default."""
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        assert "archived" not in responses.calls[0].request.params

    @responses.activate
    def test_list_archived_survives_pagination(self, http):
        """Page two of the archive must still be the archive."""
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(archived="only", limit=1)
        list(page.auto_paging_iter())
        assert responses.calls[0].request.params.get("archived") == "only"
        assert responses.calls[1].request.params.get("archived") == "only"

    @responses.activate
    def test_list_exclude_platform_runs_survives_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 2}], "has_more": False},
        )
        page = Runs(http).list(exclude_platform_runs=True, limit=1)
        list(page.auto_paging_iter())
        assert responses.calls[0].request.params.get("exclude_platform_runs") == "true"
        assert responses.calls[1].request.params.get("exclude_platform_runs") == "true"

    @responses.activate
    def test_list_several_mates_repeat_the_param_and_survive_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(teammate_ids=[3, 4], exclude_teammate_ids=[5, 6], limit=1)
        list(page.auto_paging_iter())
        assert len(responses.calls) == 2
        for call in responses.calls:
            assert "teammate_ids=3&teammate_ids=4" in call.request.url
            assert "exclude_teammate_ids=5&exclude_teammate_ids=6" in call.request.url

    def test_list_refuses_an_empty_teammate_ids(self, http):
        with pytest.raises(ValueError, match="teammate_ids is empty"):
            Runs(http).list(teammate_ids=[])

    @responses.activate
    def test_list_trigger_source_created_after_and_started_by_ride_the_wire(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(
            trigger_source="schedule",
            created_after=datetime(2026, 11, 12, 0, 0, tzinfo=UTC),
            started_by_teammate_id=3450,
        )
        params = responses.calls[0].request.params
        assert params["trigger_source"] == "schedule"
        assert params["created_after"] == "2026-11-12T00:00:00+00:00"
        assert params["started_by_teammate_id"] == "3450"

    @responses.activate
    def test_list_created_before_rides_the_wire_with_created_after_and_survives_pagination(
        self, http
    ):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(
            created_after=datetime(2026, 11, 12, 0, 0, tzinfo=UTC),
            created_before="2026-11-13T00:00:00Z",
            limit=1,
        )
        list(page.auto_paging_iter())
        assert len(responses.calls) == 2
        for call in responses.calls:
            assert call.request.params["created_after"] == "2026-11-12T00:00:00+00:00"
            assert call.request.params["created_before"] == "2026-11-13T00:00:00Z"

    @responses.activate
    def test_list_created_before_datetime_is_sent_as_iso_and_default_omits_it(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(created_before=datetime(2026, 11, 13, 0, 0, tzinfo=UTC))
        assert responses.calls[0].request.params["created_before"] == "2026-11-13T00:00:00+00:00"
        Runs(http).list()
        assert "created_before" not in responses.calls[1].request.params

    @responses.activate
    def test_list_active_window_rides_the_wire_and_survives_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(
            active_after=datetime(2026, 11, 12, 0, 0, tzinfo=UTC),
            active_before="2026-11-13T00:00:00Z",
            limit=1,
        )
        list(page.auto_paging_iter())
        assert len(responses.calls) == 2
        for call in responses.calls:
            assert call.request.params["active_after"] == "2026-11-12T00:00:00+00:00"
            assert call.request.params["active_before"] == "2026-11-13T00:00:00Z"

    @responses.activate
    def test_list_default_omits_the_active_window(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        params = responses.calls[0].request.params
        assert "active_after" not in params
        assert "active_before" not in params

    @responses.activate
    def test_list_q_and_team_id_ride_the_wire_and_survive_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(q="invoice sweep", team_id=7, limit=1)
        list(page.auto_paging_iter())
        assert len(responses.calls) == 2
        for call in responses.calls:
            assert call.request.params["q"] == "invoice sweep"
            assert call.request.params["team_id"] == "7"

    @responses.activate
    def test_list_default_omits_q_and_team_id(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        params = responses.calls[0].request.params
        assert "q" not in params
        assert "team_id" not in params

    @responses.activate
    def test_list_created_after_string_is_sent_as_given(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(created_after="2026-11-12T00:00:00Z")
        assert responses.calls[0].request.params["created_after"] == "2026-11-12T00:00:00Z"

    @responses.activate
    def test_list_default_omits_trigger_source_created_after_and_started_by(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        params = responses.calls[0].request.params
        for name in ("trigger_source", "created_after", "started_by_teammate_id"):
            assert name not in params

    @responses.activate
    def test_list_trigger_source_created_after_and_started_by_survive_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [{"id": 2}], "has_more": False})
        page = Runs(http).list(
            trigger_source="schedule",
            created_after=datetime(2026, 11, 12, 0, 0, tzinfo=UTC),
            started_by_teammate_id=3450,
            limit=1,
        )
        list(page.auto_paging_iter())
        for call in responses.calls:
            assert call.request.params["trigger_source"] == "schedule"
            assert call.request.params["created_after"] == "2026-11-12T00:00:00+00:00"
            assert call.request.params["started_by_teammate_id"] == "3450"

    @responses.activate
    def test_list_include_end_user_runs(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(include_end_user_runs=True)
        assert responses.calls[0].request.params.get("include_end_user_runs") == "true"

    @responses.activate
    def test_list_include_end_user_runs_false_is_explicit(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list(include_end_user_runs=False)
        assert responses.calls[0].request.params.get("include_end_user_runs") == "false"

    @responses.activate
    def test_list_default_omits_include_end_user_runs(self, http):
        responses.add(responses.GET, f"{BASE}/runs/", json={"data": [], "has_more": False})
        Runs(http).list()
        assert "include_end_user_runs" not in responses.calls[0].request.params

    @responses.activate
    def test_list_include_end_user_runs_survives_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 1}], "has_more": True, "next_starting_after": 1},
        )
        responses.add(
            responses.GET,
            f"{BASE}/runs/",
            json={"data": [{"id": 2}], "has_more": False},
        )
        page = Runs(http).list(include_end_user_runs=True, limit=1)
        list(page.auto_paging_iter())
        assert responses.calls[0].request.params.get("include_end_user_runs") == "true"
        assert responses.calls[1].request.params.get("include_end_user_runs") == "true"

    @responses.activate
    def test_get(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42",
            json={"id": 42, "status": "completed", "output": "Done"},
        )
        r = Runs(http).get(42)
        assert r.output == "Done"

    @responses.activate
    def test_get_forwards_user_id(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42",
            json={"id": 42, "status": "completed", "output": "Done"},
        )
        Runs(http).get(42, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_reply_streaming(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/1/reply",
            body="data: {}\n\n",
            content_type="text/event-stream",
        )
        result = Runs(http).reply(1, message="More")
        assert isinstance(result, RunStream)
        result._response.close()

    @responses.activate
    def test_reply_non_streaming(self, http):
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        result = Runs(http).reply(1, message="More", stream=False)
        assert isinstance(result, Run)

    @responses.activate
    def test_reply_can_override_task_setup_tools(self, http):
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        Runs(http).reply(1, message="More", stream=False, task_setup_tools=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["task_setup_tools"] is False

    @responses.activate
    def test_reply_can_override_feedback(self, http):
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        Runs(http).reply(1, message="More", stream=False, feedback=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["feedback"] is False

    @responses.activate
    def test_reply_explicitly_renews_recovery_budget(self, http):
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        Runs(http).reply(1, message="Continue", stream=False, reset_auto_recovery=True)
        assert json.loads(responses.calls[0].request.body)["reset_auto_recovery"] is True

    @responses.activate
    def test_reply_does_not_reset_recovery_budget_by_default(self, http):
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 1})
        Runs(http).reply(1, message="Continue", stream=False)
        assert not json.loads(responses.calls[0].request.body).get("reset_auto_recovery", False)

    @responses.activate
    def test_retry_returns_new_run(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/42/retry",
            json={"id": 99, "status": "running", "retry_of_run_id": 42, "retry_count": 1},
            status=201,
        )
        run = Runs(http).retry(42)
        assert isinstance(run, Run)
        assert run.id == 99 and run.retry_of_run_id == 42 and run.retry_count == 1

    @responses.activate
    def test_retry_passes_confirm(self, http):
        responses.add(responses.POST, f"{BASE}/runs/42/retry", json={"id": 99})
        Runs(http).retry(42, confirm=True)
        assert "confirm=true" in responses.calls[0].request.url

    @responses.activate
    def test_retry_needs_confirmation_surfaces_code(self, http):
        from m8tes._exceptions import ConflictError

        responses.add(
            responses.POST,
            f"{BASE}/runs/42/retry",
            json={"error": {"code": "retry_needs_confirmation", "message": "may repeat"}},
            status=409,
        )
        with pytest.raises(ConflictError) as exc:
            Runs(http).retry(42)
        assert exc.value.code == "retry_needs_confirmation"

    @responses.activate
    def test_cancel(self, http):
        responses.add(
            responses.POST, f"{BASE}/runs/1/cancel", json={"id": 1, "status": "cancelled"}
        )
        r = Runs(http).cancel(1)
        assert r.status == "cancelled"

    @responses.activate
    def test_cancel_forwards_user_id(self, http):
        responses.add(
            responses.POST, f"{BASE}/runs/1/cancel", json={"id": 1, "status": "cancelled"}
        )
        Runs(http).cancel(1, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_update_permission_mode(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/runs/1/permission-mode",
            json={"permission_mode": "approval"},
            status=200,
        )
        result = Runs(http).update_permission_mode(1, permission_mode="approval")
        assert result.permission_mode == "approval"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"permission_mode": "approval"}

    @responses.activate
    def test_update_permission_mode_accepts_enum(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/runs/1/permission-mode",
            json={"permission_mode": "plan"},
            status=200,
        )
        result = Runs(http).update_permission_mode(1, permission_mode=PermissionMode.PLAN)
        assert result.permission_mode == "plan"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"permission_mode": "plan"}

    @responses.activate
    def test_permissions(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/permissions",
            json=[
                {"request_id": "req_1", "tool_name": "gmail", "status": "pending"},
                {"request_id": "req_2", "tool_name": "slack", "status": "resolved"},
            ],
        )
        result = Runs(http).permissions(1)
        assert len(result) == 2
        assert all(isinstance(r, PermissionRequest) for r in result)
        assert result[0].tool_name == "gmail"
        assert result[1].status == "resolved"

    @responses.activate
    def test_permission_history_preserves_actual_grant_outcomes(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/permissions",
            json=[
                {
                    "request_id": str(index),
                    "tool_name": "Bash",
                    "status": "allowed",
                    "remembered": outcome,
                }
                for index, outcome in enumerate([True, False, None])
            ]
            + [
                {"request_id": "legacy", "tool_name": "Bash", "status": "allowed", "remember": True}
            ],
        )
        assert [request.remembered for request in Runs(http).permissions(1)] == [
            True,
            False,
            None,
            None,
        ]

    @responses.activate
    def test_approve_allow(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/1/approve",
            json={
                "request_id": "req_1",
                "tool_name": "gmail",
                "status": "allowed",
            },
        )
        result = Runs(http).approve(1, request_id="req_1", decision="allow")
        assert isinstance(result, PermissionRequest)
        assert result.status == "allowed"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"request_id": "req_1", "decision": "allow", "remember": False}

    @responses.activate
    def test_approve_deny_with_remember(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/1/approve",
            json={
                "request_id": "req_1",
                "tool_name": "gmail",
                "status": "denied",
            },
        )
        Runs(http).approve(1, request_id="req_1", decision="deny", remember=True)
        body = json.loads(responses.calls[0].request.body)
        assert body == {"request_id": "req_1", "decision": "deny", "remember": True}

    @responses.activate
    def test_answer_question(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/runs/1/answer",
            json={"status": "ok", "resumed": True},
        )
        result = Runs(http).answer(1, answers={"What priority?": "High"})
        assert result == {"status": "ok", "resumed": True}
        body = json.loads(responses.calls[0].request.body)
        assert body == {"answers": {"What priority?": "High"}}

    @responses.activate
    def test_create_with_hitl_true(self, http):
        """human_in_the_loop=True is non-default, so it IS sent in body."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, human_in_the_loop=True)
        body = json.loads(responses.calls[0].request.body)
        assert body["human_in_the_loop"] is True

    @responses.activate
    def test_create_default_hitl_not_sent(self, http):
        """human_in_the_loop omitted stays omitted in the body."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False)
        body = json.loads(responses.calls[0].request.body)
        assert "human_in_the_loop" not in body

    @responses.activate
    def test_create_explicit_false_hitl_is_sent(self, http):
        """Explicit human_in_the_loop=False is serialized for override behavior."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, human_in_the_loop=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["human_in_the_loop"] is False

    @responses.activate
    def test_create_explicit_autonomous_permission_mode_is_sent(self, http):
        """Explicit autonomous override is serialized."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        Runs(http).create(message="Do X", stream=False, permission_mode="autonomous")
        body = json.loads(responses.calls[0].request.body)
        assert body["permission_mode"] == "autonomous"

    @responses.activate
    def test_outcome(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/outcome",
            json={
                "run_id": 42,
                "status": "completed",
                "summary": "Paused 3 wasteful keywords.",
                "headline": "wasted spend cut",
                "needs_reply": False,
                "needs_reply_count": None,
                "delivery_channel": "email",
                "output_data": {"saved": 120},
                "message_count": 14,
                "input_tokens": 100,
                "output_tokens": 50,
                "total_tokens": 150,
                "cost_usd": "0.4831",
            },
        )
        outcome = Runs(http).outcome(42)
        assert isinstance(outcome, RunOutcome)
        assert outcome.summary == "Paused 3 wasteful keywords."
        assert outcome.needs_reply is False
        assert outcome.delivery_channel == "email"
        assert outcome.output_data == {"saved": 120}
        assert outcome.cost_usd == "0.4831"

    @responses.activate
    def test_messages_sends_tail_and_before_sequence(self, http):
        """New V2 cursors must reach the wire; SDK customers cannot be left behind."""
        responses.add(
            responses.GET,
            f"{BASE}/runs/42/messages",
            json=[
                {
                    "id": 1,
                    "run_id": 42,
                    "role": "assistant",
                    "content": "newest",
                    "sequence": 9,
                    "created_at": "2026-09-25T00:00:00Z",
                }
            ],
        )
        msgs = Runs(http).messages(42, tail=True, limit=50)
        assert len(msgs) == 1
        assert msgs[0].sequence == 9
        params = responses.calls[0].request.params
        assert params.get("tail") == "true"
        assert params.get("limit") == "50"
        assert "after_sequence" not in params
        assert "before_sequence" not in params

        responses.add(
            responses.GET,
            f"{BASE}/runs/42/messages",
            json=[],
        )
        Runs(http).messages(42, before_sequence=9, limit=50)
        params = responses.calls[1].request.params
        assert params.get("before_sequence") == "9"
        assert "tail" not in params

    @responses.activate
    def test_messages_omits_tail_when_false(self, http):
        responses.add(responses.GET, f"{BASE}/runs/42/messages", json=[])
        Runs(http).messages(42, after_sequence=3)
        params = responses.calls[0].request.params
        assert params.get("after_sequence") == "3"
        assert "tail" not in params
        assert "before_sequence" not in params
        assert "include_trace" not in params

    @responses.activate
    def test_messages_sends_include_trace_only_when_asked(self, http):
        """The raw trace is opt-in on the wire; the default page stays lean."""
        responses.add(responses.GET, f"{BASE}/runs/42/messages", json=[])
        Runs(http).messages(42, tail=True, include_trace=True)
        params = responses.calls[0].request.params
        assert params.get("include_trace") == "true"
        assert params.get("tail") == "true"

    @responses.activate
    def test_list_files(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/files",
            json=[{"name": "report.csv", "size": 1024}, {"name": "chart.png", "size": 2048}],
        )
        files = Runs(http).list_files(1)
        assert len(files) == 2
        assert all(isinstance(f, RunFile) for f in files)
        assert files[0].name == "report.csv"
        assert files[1].size == 2048

    @responses.activate
    def test_list_files_empty(self, http):
        responses.add(responses.GET, f"{BASE}/runs/1/files", json=[])
        assert Runs(http).list_files(1) == []

    @responses.activate
    def test_download_file(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/files/report.csv/download",
            body=b"col1,col2\na,b\n",
            content_type="text/csv",
        )
        content = Runs(http).download_file(1, "report.csv")
        assert content == b"col1,col2\na,b\n"

    @responses.activate
    def test_download_file_sends_export_format(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/files/seo-update.md/download",
            body=b"<!doctype html>",
            content_type="text/html",
        )
        assert Runs(http).download_file(1, "seo-update.md", format="html") == b"<!doctype html>"
        assert responses.calls[0].request.url.endswith("/download?format=html")

    @responses.activate
    def test_download_file_omits_format_by_default(self, http):
        responses.add(responses.GET, f"{BASE}/runs/1/files/a.md/download", body=b"# a")
        Runs(http).download_file(1, "a.md")
        assert "format" not in responses.calls[0].request.url

    @responses.activate
    def test_list_files_not_found(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/999/files",
            json={"error": {"message": "Run not found"}},
            status=404,
        )
        with pytest.raises(NotFoundError):
            Runs(http).list_files(999)

    @responses.activate
    def test_download_file_not_found(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1/files/missing.csv/download",
            json={"error": {"message": "File not found"}},
            status=404,
        )
        with pytest.raises(NotFoundError):
            Runs(http).download_file(1, "missing.csv")


# ── Convenience helpers ──────────────────────────────────────────────


class TestRunConvenienceHelpers:
    @pytest.mark.parametrize(
        ("detail", "expected"),
        [
            ({"result": "provider quota exhausted"}, "provider quota exhausted"),
            ({"error": "provider unavailable"}, "provider unavailable"),
            ({}, "The model provider returned an error."),
        ],
    )
    @responses.activate
    def test_sdk_result_failure_survives_done(self, http, detail, expected):
        frame = {"type": "sdk_success", "is_error": True, **detail}
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            body=(
                f"data: {json.dumps(frame)}\n\n"
                'data: {"type":"done","completion_state":"complete"}\n\n'
            ),
            content_type="text/event-stream",
        )
        with pytest.raises(RunFailedError, match=expected):
            list(Runs(http).stream_text(message="hi", raise_on_error=True))

    @pytest.mark.parametrize("is_error", [False, None])
    @responses.activate
    def test_successful_sdk_result_is_not_a_failure(self, http, is_error):
        frame = {"type": "sdk_success", "is_error": is_error, "result": "Done"}
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            body=(
                'data: {"type":"text-delta","delta":"Hello"}\n\n'
                f"data: {json.dumps(frame)}\n\n"
                'data: {"type":"done","completion_state":"complete"}\n\n'
            ),
            content_type="text/event-stream",
        )
        assert list(Runs(http).stream_text(message="hi", raise_on_error=True)) == ["Hello"]

    @responses.activate
    def test_create_and_wait(self, http):
        """create_and_wait calls create(stream=False) then polls until completed."""
        # Mock create (returns running)
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        # Mock poll (returns completed)
        responses.add(
            responses.GET, f"{BASE}/runs/1", json={"id": 1, "status": "completed", "output": "done"}
        )
        run = Runs(http).create_and_wait(message="Do X")
        assert isinstance(run, Run)
        assert run.status == "completed"
        # Verify create was called with stream=False
        body = json.loads(responses.calls[0].request.body)
        assert body["stream"] is False

    @responses.activate
    def test_create_and_wait_leaves_built_in_tool_toggles_to_the_agent(self, http):
        """Unset toggles stay out of the body (create() does the same), so an agent that turned
        memory or history off keeps it off. They were forced to True before."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        responses.add(responses.GET, f"{BASE}/runs/1", json={"id": 1, "status": "completed"})
        Runs(http).create_and_wait(message="Do X")
        body = json.loads(responses.calls[0].request.body)
        for key in ("memory", "history", "task_setup_tools", "feedback"):
            assert key not in body, key

    @responses.activate
    def test_create_and_wait_sends_a_toggle_the_caller_turned_off(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        responses.add(responses.GET, f"{BASE}/runs/1", json={"id": 1, "status": "completed"})
        Runs(http).create_and_wait(message="Do X", memory=False, history=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["memory"] is False
        assert body["history"] is False

    @responses.activate
    def test_create_and_wait_forwards_idempotency_key_and_files(self, http):
        """Both are accepted by create(); the docs tell readers to pass their own key to survive
        a restart, and create_and_wait could not take it."""
        responses.add(
            responses.POST, f"{BASE}/runs/with-files", json={"id": 1, "status": "running"}
        )
        responses.add(responses.GET, f"{BASE}/runs/1", json={"id": 1, "status": "completed"})
        Runs(http).create_and_wait(
            message="Summarize",
            files=[("data.csv", b"a,b\n1,2\n")],
            idempotency_key="job-7",
        )
        req = responses.calls[0].request
        assert req.headers["Idempotency-Key"] == "job-7"
        assert "multipart/form-data" in req.headers["Content-Type"]

    @responses.activate
    def test_create_and_wait_forwards_user_id_on_poll(self, http):
        """Strict mode needs user_id on every GET /runs/{id} — create_and_wait must not drop it."""
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 1, "status": "running"})
        responses.add(
            responses.GET,
            f"{BASE}/runs/1",
            json={"id": 1, "status": "completed", "output": "done"},
        )
        Runs(http).create_and_wait(message="Do X", user_id="alice")
        assert json.loads(responses.calls[0].request.body)["user_id"] == "alice"
        assert responses.calls[1].request.params.get("user_id") == "alice"

    @responses.activate
    def test_create_and_wait_inherits_stamped_user_id_when_create_omits_it(self, http):
        """Agent-inherited scope on the create response must feed the poll loop."""
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            json={"id": 1, "status": "running", "user_id": "inherited"},
        )
        responses.add(
            responses.GET,
            f"{BASE}/runs/1",
            json={"id": 1, "status": "completed", "output": "done", "user_id": "inherited"},
        )
        Runs(http).create_and_wait(message="Do X", teammate_id=7)
        assert "user_id" not in json.loads(responses.calls[0].request.body)
        assert responses.calls[1].request.params.get("user_id") == "inherited"

    @responses.activate
    def test_create_and_wait_prefers_stamped_user_id_over_create_kwarg(self, http):
        """Resolved owner on the create response wins over a different create kwarg."""
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            json={"id": 1, "status": "running", "user_id": "resolved"},
        )
        responses.add(
            responses.GET,
            f"{BASE}/runs/1",
            json={"id": 1, "status": "completed", "output": "done", "user_id": "resolved"},
        )
        Runs(http).create_and_wait(message="Do X", user_id="requested")
        assert json.loads(responses.calls[0].request.body)["user_id"] == "requested"
        assert responses.calls[1].request.params.get("user_id") == "resolved"

    @responses.activate
    def test_poll_forwards_user_id(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/runs/1",
            json={"id": 1, "status": "completed", "output": "done"},
        )
        Runs(http).poll(1, user_id="alice", interval=0.01)
        assert responses.calls[0].request.params.get("user_id") == "alice"

    @responses.activate
    def test_reply_and_wait(self, http):
        """reply_and_wait calls reply(stream=False) then polls until completed."""
        responses.add(responses.POST, f"{BASE}/runs/1/reply", json={"id": 2, "status": "running"})
        responses.add(
            responses.GET, f"{BASE}/runs/2", json={"id": 2, "status": "completed", "output": "ok"}
        )
        run = Runs(http).reply_and_wait(1, message="More")
        assert isinstance(run, Run)
        assert run.status == "completed"

    @responses.activate
    def test_stream_text(self, http):
        """stream_text yields only text delta strings."""
        sse = (
            'data: {"type": "text-delta", "delta": "Hello"}\n\n'
            'data: {"type": "tool-call-begin", "toolName": "gmail"}\n\n'
            'data: {"type": "text-delta", "delta": " world"}\n\n'
            # The API ends a finished run's stream with `done`. A body that just
            # stops is a cut stream (tests/unit/test_v2_stream_drop.py).
            'data: {"type": "done", "stop_reason": "end_turn"}\n\n'
        )
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            body=sse,
            content_type="text/event-stream",
        )
        chunks = list(Runs(http).stream_text(message="Do X"))
        assert chunks == ["Hello", " world"]

    # A failed run must not look like a successful empty one. `stream_text` filters the
    # stream down to text deltas, so an error frame was dropped on the floor: an
    # error-only run yielded ZERO chunks and the caller's `for` loop exited normally, and
    # an error after some text left a truncated answer that read as complete. That is the
    # "no silent fallbacks" rule broken on the very first call the quickstart shows.
    # `RunStream` already knew how to raise; `stream_text` just never passed the flag.
    @responses.activate
    def test_stream_text_can_raise_on_a_failed_run(self, http):
        # `error` is the field the parser reads (streaming.py builds ErrorEvent from
        # `data["error"]`). Naming it `errorText` here would still raise — but on
        # "Unknown error", so the test would pass for the wrong reason and prove nothing
        # about the message reaching the caller.
        sse = (
            'data: {"type": "text-delta", "delta": "Partial"}\n\n'
            'data: {"type": "error", "error": "model exploded"}\n\n'
        )
        responses.add(responses.POST, f"{BASE}/runs/", body=sse, content_type="text/event-stream")
        with pytest.raises(RunFailedError) as exc:
            list(Runs(http).stream_text(message="Do X", raise_on_error=True))
        assert "model exploded" in str(exc.value)

    # `type: "error"` is not the only way a run fails, and for a hosted runtime it is not
    # even the common way. A sandbox that never boots, a runner killed by OOM, or an
    # exhausted quota are TERMINAL failures the backend marks the run failed on, and each
    # arrives as its own frame — none of them is an `error` frame. Before this, they were
    # not recorded as errors at all, so `raise_on_error=True` returned an empty loop and
    # the run looked like a success with nothing to say. That is the same silent-failure
    # bug one layer down from where it was first fixed.
    @pytest.mark.parametrize(
        "frame",
        [
            '{"type": "sdk_error", "error": "model call failed"}',
            '{"type": "AGENT_RUNNER_DIED", "error": "runner died", "suspected_oom": true}',
            '{"type": "SANDBOX_QUOTA_EXHAUSTED", "error": "no capacity"}',
            '{"type": "SANDBOX_BOOT_TIMEOUT", "error": "boot timed out"}',
            '{"type": "SANDBOX_UNAVAILABLE", "error": "unavailable"}',
            '{"type": "SNAPSHOT_VERSION_MISMATCH", "error": "stale snapshot"}',
            '{"type": "RUNNER_LIFECYCLE_ERROR", "error": "lifecycle"}',
        ],
    )
    @responses.activate
    def test_terminal_failure_frames_count_as_errors(self, http, frame):
        responses.add(
            responses.POST,
            f"{BASE}/runs/",
            body=f"data: {frame}\n\n",
            content_type="text/event-stream",
        )
        with pytest.raises(RunFailedError):
            list(Runs(http).stream_text(message="Do X", raise_on_error=True))

    @responses.activate
    def test_stream_text_stays_silent_by_default(self, http):
        """The new flag is opt-in — the old behaviour is unchanged for existing callers."""
        sse = 'data: {"type": "error", "error": "model exploded"}\n\n'
        responses.add(responses.POST, f"{BASE}/runs/", body=sse, content_type="text/event-stream")
        # No raise, no output: exactly the trap the flag exists to let callers avoid.
        assert list(Runs(http).stream_text(message="Do X")) == []


# ── Tasks (advanced) ─────────────────────────────────────────────────


class TestTasks:
    @responses.activate
    def test_get_update_delete_forward_user_id(self, http):
        task_json = {"id": 5, "teammate_id": 2, "instructions": "x"}
        responses.add(responses.GET, f"{BASE}/tasks/5", json=task_json)
        responses.add(responses.PATCH, f"{BASE}/tasks/5", json=task_json)
        responses.add(responses.DELETE, f"{BASE}/tasks/5", status=204)
        Tasks(http).get(5, user_id="alice")
        assert responses.calls[0].request.params.get("user_id") == "alice"
        Tasks(http).update(5, user_id="alice", name="N")
        assert responses.calls[1].request.params.get("user_id") == "alice"
        Tasks(http).delete(5, user_id="alice")
        assert responses.calls[2].request.params.get("user_id") == "alice"

    @responses.activate
    def test_update_status_sends_status_and_omits_when_unset(self, http):
        task_json = {"id": 5, "teammate_id": 2, "instructions": "x", "status": "disabled"}
        responses.add(responses.PATCH, f"{BASE}/tasks/5", json=task_json)
        responses.add(responses.PATCH, f"{BASE}/tasks/5", json=task_json)
        task = Tasks(http).update(5, status="disabled")
        assert task.status == "disabled"
        assert json.loads(responses.calls[0].request.body) == {"status": "disabled"}
        Tasks(http).update(5, name="N")
        assert "status" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_list_include_archived_param(self, http):
        responses.add(
            responses.GET, f"{BASE}/tasks/", json={"data": [], "has_more": False}, status=200
        )
        responses.add(
            responses.GET, f"{BASE}/tasks/", json={"data": [], "has_more": False}, status=200
        )
        Tasks(http).list(include_archived=True)
        assert responses.calls[0].request.params.get("include_archived") == "true"
        Tasks(http).list()
        assert "include_archived" not in responses.calls[1].request.params

    @responses.activate
    def test_enable_webhook(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/1/webhook",
            json={"enabled": True, "url": "https://api.m8tes.ai/api/v1/webhooks/tasks/1/whk_abc"},
            status=201,
        )
        result = Tasks(http).enable_webhook(1)
        assert isinstance(result, TeammateWebhook)
        assert result.enabled is True
        assert "whk_abc" in result.url

    @responses.activate
    def test_disable_webhook(self, http):
        responses.add(responses.DELETE, f"{BASE}/tasks/1/webhook", status=204)
        Tasks(http).disable_webhook(1)
        assert responses.calls[0].request.method == "DELETE"

    @responses.activate
    def test_set_webhook_enabled(self, http):
        """PATCH pauses/resumes without rotating the token — the URL survives."""
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/1/webhook",
            json={"enabled": False, "url": "https://api.m8tes.ai/api/v1/webhooks/tasks/1/whk_ab…"},
        )
        result = Tasks(http).set_webhook_enabled(1, enabled=False)
        assert isinstance(result, TeammateWebhook)
        assert result.enabled is False
        assert json.loads(responses.calls[0].request.body) == {"enabled": False}

    @responses.activate
    def test_create(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/",
            json={"id": 1, "teammate_id": 2, "instructions": "Do X"},
            status=201,
        )
        t = Tasks(http).create(teammate_id=2, instructions="Do X")
        assert isinstance(t, Task)
        assert t.teammate_id == 2

    @responses.activate
    def test_create_with_user_id(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/",
            json={"id": 1, "teammate_id": 2, "instructions": "Do", "user_id": "cust_1"},
            status=201,
        )
        t = Tasks(http).create(teammate_id=2, instructions="Do", user_id="cust_1")
        assert t.user_id == "cust_1"
        body = json.loads(responses.calls[0].request.body)
        assert body["user_id"] == "cust_1"

    @responses.activate
    def test_create_sends_permission_mode(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/",
            json={"id": 1, "teammate_id": 2, "instructions": "Do"},
            status=201,
        )
        Tasks(http).create(
            teammate_id=2,
            instructions="Do",
            permission_mode="approval",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["permission_mode"] == "approval"

    @responses.activate
    def test_create_sends_workflow_stage(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/",
            json={
                "id": 1,
                "teammate_id": 2,
                "instructions": "Do",
                "workflow_stage": "planning",
            },
            status=201,
        )
        Tasks(http).create(
            teammate_id=2,
            instructions="Do",
            workflow_stage="planning",
        )
        assert json.loads(responses.calls[0].request.body)["workflow_stage"] == "planning"

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/tasks/",
            json={"data": [{"id": 1, "teammate_id": 2, "instructions": "Do"}], "has_more": False},
        )
        result = Tasks(http).list()
        assert len(result.data) == 1

    @responses.activate
    def test_get(self, http):
        responses.add(
            responses.GET, f"{BASE}/tasks/1", json={"id": 1, "teammate_id": 2, "instructions": "Do"}
        )
        t = Tasks(http).get(1)
        assert t.id == 1

    @responses.activate
    def test_update(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/1",
            json={"id": 1, "teammate_id": 2, "instructions": "New"},
        )
        t = Tasks(http).update(1, instructions="New")
        assert t.instructions == "New"

    @responses.activate
    def test_update_sends_only_provided_fields(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/1",
            json={"id": 1, "teammate_id": 2, "instructions": "X"},
        )
        Tasks(http).update(1, instructions="X", expected_output="Y")
        body = json.loads(responses.calls[0].request.body)
        assert body == {"instructions": "X", "expected_output": "Y"}

    @responses.activate
    def test_update_sends_permission_mode(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/1",
            json={"id": 1, "teammate_id": 2, "instructions": "X"},
        )
        Tasks(http).update(1, permission_mode="plan")
        body = json.loads(responses.calls[0].request.body)
        assert body == {"permission_mode": "plan"}

    @responses.activate
    def test_update_sends_workflow_stage(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/1",
            json={
                "id": 1,
                "teammate_id": 2,
                "instructions": "X",
                "workflow_stage": "queue",
            },
        )
        Tasks(http).update(1, workflow_stage="queue")
        assert json.loads(responses.calls[0].request.body) == {"workflow_stage": "queue"}

    @responses.activate
    def test_run_non_streaming(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={
                "id": 42,
                "teammate_id": 1,
                "status": "running",
                "created_at": "2026-01-01T00:00:00Z",
            },
        )
        run = Tasks(http).run(10, stream=False)
        assert isinstance(run, Run)
        assert run.id == 42
        body = json.loads(responses.calls[0].request.body)
        assert body["stream"] is False

    @responses.activate
    def test_run_streaming(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            body="data: {}\n\n",
            content_type="text/event-stream",
        )
        result = Tasks(http).run(10, stream=True)
        assert isinstance(result, RunStream)
        result._response.close()

    @responses.activate
    def test_run_passes_optional_fields(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/5/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(
            5, stream=False, user_id="u_1", metadata={"k": "v"}, permission_mode="approval"
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["user_id"] == "u_1"
        assert body["metadata"] == {"k": "v"}
        assert body["permission_mode"] == "approval"

    @responses.activate
    def test_run_can_disable_task_setup_tools(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, task_setup_tools=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["task_setup_tools"] is False

    @responses.activate
    def test_run_can_disable_feedback(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, feedback=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["feedback"] is False

    @responses.activate
    def test_run_accepts_permission_mode_enum(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(
            10,
            stream=False,
            human_in_the_loop=True,
            permission_mode=PermissionMode.APPROVAL,
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["permission_mode"] == "approval"

    @responses.activate
    def test_run_with_hitl_true(self, http):
        """human_in_the_loop=True is non-default, so it IS sent in body."""
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, human_in_the_loop=True)
        body = json.loads(responses.calls[0].request.body)
        assert body["human_in_the_loop"] is True

    @responses.activate
    def test_run_default_hitl_not_sent(self, http):
        """human_in_the_loop omitted stays omitted in the body."""
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False)
        body = json.loads(responses.calls[0].request.body)
        assert "human_in_the_loop" not in body

    @responses.activate
    def test_run_explicit_false_hitl_is_sent(self, http):
        """Explicit human_in_the_loop=False is serialized for task-run overrides."""
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, human_in_the_loop=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["human_in_the_loop"] is False

    @responses.activate
    def test_run_explicit_autonomous_permission_mode_is_sent(self, http):
        """Explicit autonomous override is serialized for task runs."""
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, permission_mode="autonomous")
        body = json.loads(responses.calls[0].request.body)
        assert body["permission_mode"] == "autonomous"

    @responses.activate
    def test_run_with_model(self, http):
        """model is a per-run override: sent when provided, omitted otherwise."""
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        responses.add(
            responses.POST,
            f"{BASE}/tasks/10/runs",
            json={"id": 2, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
        )
        Tasks(http).run(10, stream=False, model="opus")
        assert json.loads(responses.calls[0].request.body)["model"] == "opus"
        Tasks(http).run(10, stream=False)
        assert "model" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_delete(self, http):
        responses.add(responses.DELETE, f"{BASE}/tasks/1", status=204)
        Tasks(http).delete(1)


class TestTaskTriggers:
    @responses.activate
    def test_create_schedule(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/tasks/1/triggers/",
            json={"id": 10, "type": "schedule", "enabled": True, "cron": "0 9 * * 1"},
            status=201,
        )
        t = TaskTriggers(http).create(1, type="schedule", cron="0 9 * * 1")
        assert isinstance(t, Trigger)
        assert t.cron == "0 9 * * 1"

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET, f"{BASE}/tasks/1/triggers/", json=[{"id": 10, "type": "schedule"}]
        )
        result = TaskTriggers(http).list(1)
        assert len(result) == 1

    @responses.activate
    def test_delete(self, http):
        responses.add(responses.DELETE, f"{BASE}/tasks/1/triggers/10", status=204)
        TaskTriggers(http).delete(1, 10)


class TestTriggers:
    @responses.activate
    def test_list_forwards_filters_and_uses_composite_cursor(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/triggers/",
            json={
                "data": [
                    {
                        "id": "schedule_10",
                        "task_id": 7,
                        "task_name": "daily report",
                        "type": "schedule",
                        "enabled": False,
                        "cron": "0 9 * * *",
                    }
                ],
                "has_more": True,
            },
        )
        responses.add(
            responses.GET,
            f"{BASE}/triggers/",
            json={"data": [], "has_more": False},
        )

        page = Triggers(http).list(user_id="customer_1", type="schedule", task_id=7, limit=1)
        items = list(page.auto_paging_iter())

        assert isinstance(page.data[0], Trigger)
        assert page.data[0].task_id == 7
        assert page.data[0].task_name == "daily report"
        assert page.data[0].enabled is False
        assert responses.calls[0].request.params == {
            "user_id": "customer_1",
            "type": "schedule",
            "task_id": "7",
            "limit": "1",
        }
        assert responses.calls[1].request.params["starting_after"] == "7:schedule_10"
        assert len(items) == 1

    @responses.activate
    def test_include_last_run_rides_the_wire_and_survives_pagination(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/triggers/",
            json={
                "data": [{"id": "schedule_10", "task_id": 7, "type": "schedule", "enabled": True}],
                "has_more": True,
            },
        )
        responses.add(responses.GET, f"{BASE}/triggers/", json={"data": [], "has_more": False})
        page = Triggers(http).list(type="schedule", include_last_run=True, limit=1)
        list(page.auto_paging_iter())
        assert responses.calls[0].request.params["include_last_run"] == "true"
        assert responses.calls[1].request.params["include_last_run"] == "true"

    @responses.activate
    def test_default_list_does_not_ask_for_run_history(self, http):
        responses.add(responses.GET, f"{BASE}/triggers/", json={"data": [], "has_more": False})
        Triggers(http).list(type="schedule")
        assert "include_last_run" not in responses.calls[0].request.params

    @responses.activate
    def test_schedule_health_fields_are_parsed(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/triggers/",
            json={
                "data": [
                    {
                        "id": "schedule_10",
                        "task_id": 7,
                        "type": "schedule",
                        "enabled": False,
                        "pause_reason": "funding_required",
                        "failure_streak": 3,
                        "missed_occurrence_at": "2026-12-07T06:00:00Z",
                        "last_run": {
                            "run_id": 99,
                            "status": "failed",
                            "created_at": "2026-11-12T08:00:00Z",
                            "updated_at": "2026-11-12T08:02:00Z",
                            "error_code": "rate_limited",
                            "failure_kind": "limit",
                            "next_retry_at": "2026-11-12T17:10:00Z",
                            "auto_retry_count": 1,
                        },
                    },
                    {"id": "schedule_11", "task_id": 8, "type": "schedule", "enabled": True},
                ],
                "has_more": False,
            },
        )
        first, second = Triggers(http).list(type="schedule", include_last_run=True).data
        assert first.pause_reason == "funding_required"
        assert first.failure_streak == 3
        assert first.missed_occurrence_at == "2026-12-07T06:00:00Z"
        assert isinstance(first.last_run, TriggerLastRun)
        assert first.last_run.run_id == 99
        assert first.last_run.failure_kind == "limit"
        assert first.last_run.next_retry_at == "2026-11-12T17:10:00Z"
        assert first.last_run.auto_retry_count == 1
        # A schedule the server sent none for keeps None, never a made-up zero.
        assert second.pause_reason is None
        assert second.last_run is None
        assert second.failure_streak is None
        assert second.missed_occurrence_at is None


# ── Apps ─────────────────────────────────────────────────────────────


class TestApps:
    @responses.activate
    def test_provider_setup_methods_are_typed_and_scope_exact(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/apps/google%3Aads/customers",
            json={"data": [{"id": "123", "descriptive_name": "Acme"}], "refreshed": True},
        )
        responses.add(
            responses.PUT,
            f"{BASE}/apps/google%3Aads/customer",
            json={"account_id": "123"},
        )
        customers = Apps(http).list_customers("google:ads", refresh=True, user_id="tenant")
        selection = Apps(http).select_customer("google:ads", "123", user_id="tenant")
        assert customers.data[0].descriptive_name == "Acme"
        assert customers.refreshed is True
        assert selection.account_id == "123"
        assert responses.calls[0].request.params == {"refresh": "True", "user_id": "tenant"}
        assert json.loads(responses.calls[1].request.body) == {
            "account_id": "123",
            "user_id": "tenant",
        }

    @responses.activate
    def test_native_google_completion_and_search_console_methods(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/google%3Asearch_console/connect/complete",
            json={"status": "connected", "app": "google:search_console"},
        )
        Apps(http).connect_complete(
            "google:search_console",
            "state",
            code="code",
            redirect_uri="https://app.test/callback",
            user_id="tenant",
        )
        assert json.loads(responses.calls[0].request.body) == {
            "connection_id": "state",
            "code": "code",
            "redirect_uri": "https://app.test/callback",
            "user_id": "tenant",
        }
        responses.add(
            responses.GET,
            f"{BASE}/apps/google%3Asearch_console/sites",
            json={
                "data": [{"site_url": "sc-domain:example.com", "permission_level": "owner"}],
                "refreshed": False,
            },
        )
        sites = Apps(http).list_sites("google:search_console")
        assert sites.data[0].site_url == "sc-domain:example.com"

    @responses.activate
    def test_slack_setup_methods(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/apps/slack%3Amessaging/workspaces",
            json={"available": True, "data": [{"team_id": "T1", "team_name": "Acme"}]},
        )
        responses.add(
            responses.GET,
            f"{BASE}/apps/slack%3Amessaging/members",
            json={"data": [{"id": "U1", "name": "Ada"}]},
        )
        responses.add(
            responses.GET,
            f"{BASE}/apps/slack%3Amessaging/channels",
            json={
                "data": [
                    {
                        "id": "C1",
                        "name": "general",
                        "team_id": "T1",
                        "is_private": False,
                        "is_member": True,
                    }
                ]
            },
        )
        responses.add(
            responses.POST,
            f"{BASE}/apps/slack%3Amessaging/install",
            json={"authorization_url": "https://slack.test/oauth"},
        )
        responses.add(
            responses.POST,
            f"{BASE}/apps/slack%3Amessaging/claim",
            json={"status": "connected", "team_id": "T1"},
        )
        responses.add(responses.DELETE, f"{BASE}/apps/slack%3Amessaging/workspaces/T1", status=204)
        apps = Apps(http)
        assert apps.list_workspaces("slack:messaging").data[0].team_name == "Acme"
        assert apps.list_members("slack:messaging")[0].name == "Ada"
        assert apps.list_channels("slack:messaging")[0].name == "general"
        assert apps.install("slack:messaging", return_to="/apps").authorization_url.startswith(
            "https"
        )
        assert apps.claim("slack:messaging", ticket="ticket").team_id == "T1"
        apps.disconnect_workspace("slack:messaging", "T1")
        assert json.loads(responses.calls[3].request.body) == {"return_to": "/apps"}
        assert json.loads(responses.calls[4].request.body) == {"ticket": "ticket"}

    @responses.activate
    def test_aggregate_connections_and_key_options(self, http):
        responses.add(
            responses.GET, f"{BASE}/apps/connections", json={"data": [], "has_more": False}
        )
        assert Apps(http).connections.list(user_id="customer").data == []
        assert responses.calls[0].request.params["user_id"] == "customer"
        responses.add(
            responses.POST,
            f"{BASE}/apps/regional%3Asearch/connect/api-key",
            json={"status": "connected", "app": "regional:search"},
        )
        Apps(http).connect_api_key("regional:search", "key", options={"region": "eu"}, agent_id=12)
        assert json.loads(responses.calls[1].request.body) == {
            "api_key": "key",
            "options": {"region": "eu"},
            "agent_id": 12,
        }

    @responses.activate
    def test_external_oauth_methods(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/asana/connect/external-oauth",
            json={
                "authorization_url": "https://provider.test",
                "state": "state",
                "expires_in": 1800,
            },
        )
        result = Apps(http).connect_external_oauth("asana", "https://app.test/callback")
        assert result.state == "state"
        responses.add(
            responses.POST,
            f"{BASE}/apps/asana/connect/external-oauth/complete",
            json={"status": "connected", "app": "asana"},
        )
        Apps(http).complete_external_oauth(
            "asana",
            code="code",
            state=result.state,
            redirect_uri="https://app.test/callback",
            agent_id=12,
        )
        assert json.loads(responses.calls[1].request.body)["agent_id"] == 12

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/apps/",
            json={
                "data": [
                    {
                        "name": "gmail",
                        "display_name": "Gmail",
                        "category": "email",
                        "connected": False,
                        "logo_url": "/logos/gmail.svg",
                    }
                ],
                "has_more": False,
            },
        )
        result = Apps(http).list()
        assert len(result.data) == 1
        assert isinstance(result.data[0], App)
        assert result.data[0].name == "gmail"
        assert result.data[0].logo_url == "/logos/gmail.svg"
        # GET /apps/ accepts ONLY user_id. This test used to call list(limit=2)
        # and assert "limit=2" was on the wire — against a mock, so it passed
        # while a real server answered 422 `Unknown query parameter`. Assert the
        # opposite now: nothing but user_id may ever be sent.
        url = responses.calls[0].request.url
        assert "limit" not in url
        assert "starting_after" not in url

    @responses.activate
    def test_list_scoped_to_end_user(self, http):
        responses.add(responses.GET, f"{BASE}/apps/", json={"data": [], "has_more": False})
        Apps(http).list(user_id="cust_1")
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_list_connections_forwards_user_id_and_parses_details(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/apps/gmail/connections",
            json={
                "data": [
                    {
                        "connection_id": "ca_123",
                        "status": "expired",
                        "account_label": "ops@example.com",
                        "scopes": ["https://mail.google.com/"],
                        "updated_at": "2026-08-18T12:00:00Z",
                    }
                ],
                "has_more": False,
            },
        )

        result = Apps(http).connections.list("gmail", user_id="cust_1")

        assert isinstance(result.data[0], AppConnectionDetails)
        assert result.data[0].status == "expired"
        assert result.data[0].account_label == "ops@example.com"
        assert responses.calls[0].request.params.get("user_id") == "cust_1"

    @responses.activate
    def test_add_account_reaches_every_connect_payload(self, http):
        import json as _json

        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect",
            json={"authorization_url": "https://x", "connection_id": "c"},
        )
        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect/complete",
            json={"status": "connected", "app": "gmail"},
        )
        responses.add(
            responses.POST,
            f"{BASE}/apps/linear/connect/api-key",
            json={"status": "connected", "app": "linear"},
        )
        apps = Apps(http)
        apps.connect_oauth("gmail", "https://www.m8tes.ai/apps", add_account=True)
        apps.connect_complete("gmail", claim_ticket="t", add_account=True)
        apps.connect_api_key("linear", "k", add_account=True)
        apps.connect_api_key("linear", "k")

        bodies = [_json.loads(call.request.body) for call in responses.calls]
        assert [b.get("add_account") for b in bodies] == [True, True, True, None]

    @responses.activate
    def test_update_and_delete_one_connection_forward_user_id(self, http):
        import json as _json

        responses.add(
            responses.PATCH,
            f"{BASE}/apps/connections/42",
            json={
                "connection_id": None,
                "id": 42,
                "name": "ops@acme.com",
                "label": "ops@acme.com",
                "notes": "support",
                "status": "active",
                "account_label": None,
                "scopes": [],
                "updated_at": "2026-09-22T00:00:00Z",
            },
        )
        responses.add(responses.DELETE, f"{BASE}/apps/connections/42", status=204)

        conn = Apps(http).connections.update(42, label="ops@acme.com", user_id="cust_1")
        Apps(http).connections.delete(42, user_id="cust_1")

        assert (conn.id, conn.name, conn.notes) == (42, "ops@acme.com", "support")
        assert _json.loads(responses.calls[0].request.body) == {"label": "ops@acme.com"}
        assert all(c.request.params.get("user_id") == "cust_1" for c in responses.calls)

    @responses.activate
    def test_every_2_7_1_call_shape_still_works(self, http):
        """Backwards-compatibility matrix for the 2.7.2 apps.list() change.

        Removing `limit`/`starting_after` looked safe because the API rejects
        them, but `_build_params` drops `limit` at its old default of 20 — so
        `apps.list()` and `apps.list(limit=20)` were SUCCEEDING, and deleting the
        parameters would have turned working code into a TypeError in a PATCH
        release. Every shape a 2.7.1 user could have written is pinned here.
        """
        import warnings

        cases = [
            ({}, False),
            ({"user_id": "u"}, False),
            ({"limit": 20}, False),  # the old default: worked, so must stay silent
            ({"limit": 50}, True),  # would have 422'd: warn
            ({"starting_after": None}, False),
            ({"starting_after": "x"}, True),
        ]
        for kwargs, should_warn in cases:
            responses.add(responses.GET, f"{BASE}/apps/", json={"data": [], "has_more": False})
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                Apps(http).list(**kwargs)  # must never raise
                warned = any(issubclass(c.category, DeprecationWarning) for c in caught)
            url = responses.calls[-1].request.url
            assert warned is should_warn, f"{kwargs}: warned={warned}, expected {should_warn}"
            # Neither param may ever reach the API — it 422s on both.
            assert "limit" not in url and "starting_after" not in url, f"{kwargs} leaked a param"

    @responses.activate
    def test_list_keeps_pagination_params_accepted_but_ignored(self, http):
        """Removing them outright would break calls that were SUCCEEDING.

        `_build_params` drops `limit` at its old default of 20, so
        `apps.list(limit=20)` and `apps.list(starting_after=None)` both worked;
        only a non-default value reached the API and 422'd. So the params stay,
        warn, and are never sent.
        """
        responses.add(responses.GET, f"{BASE}/apps/", json={"data": [], "has_more": False})
        responses.add(responses.GET, f"{BASE}/apps/", json={"data": [], "has_more": False})

        # The previously-working call must neither raise NOR warn: limit=20 was
        # the old default and never reached the API, so that code was correct.
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            Apps(http).list(limit=20)
        assert "limit" not in responses.calls[0].request.url

        with pytest.warns(DeprecationWarning, match="not paginated"):
            Apps(http).list(limit=50, starting_after="gmail")
        assert "limit" not in responses.calls[1].request.url
        assert "starting_after" not in responses.calls[1].request.url

    @responses.activate
    def test_list_does_not_page(self, http):
        """The catalog is unpaginated, so iterating must finish on page one.

        This replaced a test that mocked a SECOND /apps/ page and asserted the
        client sent `starting_after=gmail`. The real API answers that with a 422,
        and never sets has_more=True on this route, so the old test was pinning
        behaviour that could only exist against the mock.
        """
        responses.add(
            responses.GET,
            f"{BASE}/apps/",
            json={
                "data": [
                    {
                        "name": "gmail",
                        "display_name": "Gmail",
                        "category": "email",
                        "connected": True,
                    }
                ],
                "has_more": False,
            },
        )

        page = Apps(http).list(user_id="cust_1")
        assert [app.name for app in page.auto_paging_iter()] == ["gmail"]
        assert len(responses.calls) == 1
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_connect(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect",
            json={
                "authorization_url": "https://accounts.google.com/o/oauth2",
                "connection_id": "conn_1",
            },
            status=200,
        )
        result = Apps(http).connect("gmail", "https://myapp.com/callback", user_id="cust_1")
        assert isinstance(result, AppConnectionInitiation)
        assert result.authorization_url == "https://accounts.google.com/o/oauth2"
        assert result.connection_id == "conn_1"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"redirect_uri": "https://myapp.com/callback", "user_id": "cust_1"}

    @responses.activate
    def test_connect_oauth(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect",
            json={
                "authorization_url": "https://accounts.google.com/o/oauth2",
                "connection_id": "conn_oauth",
            },
            status=200,
        )
        result = Apps(http).connect_oauth("gmail", "https://myapp.com/callback", user_id="cust_1")
        assert isinstance(result, AppConnectionInitiation)
        assert result.connection_id == "conn_oauth"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"redirect_uri": "https://myapp.com/callback", "user_id": "cust_1"}

    @responses.activate
    def test_connect_api_key(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/gemini/connect/api-key",
            json={"status": "connected", "app": "gemini"},
            status=200,
        )
        result = Apps(http).connect_api_key("gemini", "sk_test_123", user_id="cust_1")
        assert isinstance(result, AppConnectionResult)
        assert result.status == "connected"
        body = json.loads(responses.calls[0].request.body)
        assert body == {"api_key": "sk_test_123", "user_id": "cust_1"}

    @responses.activate
    def test_connect_complete(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect/complete",
            json={"status": "connected", "app": "gmail"},
            status=200,
        )
        result = Apps(http).connect_complete("gmail", "conn_1", user_id="cust_1")
        assert isinstance(result, AppConnectionResult)
        assert result.status == "connected"
        assert result.app == "gmail"
        body = json.loads(responses.calls[0].request.body)
        # End-user scope is unchanged: the developer names the connection, no ticket.
        assert body == {"connection_id": "conn_1", "user_id": "cust_1"}

    @responses.activate
    def test_connect_complete_account_scope_sends_the_claim_ticket(self, http):
        """Account-level completion carries the ticket, and nothing else needs to.

        The ticket is what proves the caller is the account that started the flow; the
        backend 400s without it. A payload that dropped it would break every first-party
        connect at the last step.
        """
        responses.add(
            responses.POST,
            f"{BASE}/apps/gmail/connect/complete",
            json={"status": "connected", "app": "gmail"},
            status=200,
        )
        Apps(http).connect_complete("gmail", claim_ticket="tk_abc")
        assert json.loads(responses.calls[0].request.body) == {"claim_ticket": "tk_abc"}

    @responses.activate
    def test_disconnect(self, http):
        responses.add(responses.DELETE, f"{BASE}/apps/gmail/connections", status=204)
        Apps(http).disconnect("gmail", user_id="cust_1")
        assert "user_id=cust_1" in responses.calls[0].request.url


# ── Memories ────────────────────────────────────────────────────────


class TestDocuments:
    document: ClassVar[dict] = {
        "id": 7,
        "scope": "teammate",
        "name": "latest-report",
        "summary": "Weekly report",
        "mime_type": "text/markdown",
        "size_bytes": 12,
        "source": "agent_generated",
        "source_run_id": 42,
        "agent_id": 3,
        "user_id": "cust_1",
        "created_at": "2026-08-18T09:00:00Z",
        "updated_at": "2026-08-18T09:00:00Z",
    }

    @responses.activate
    def test_list_sends_scope_agent_and_user_id(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/documents",
            json={"data": [self.document], "has_more": False},
            status=200,
        )

        page = Documents(http).list(scope="teammate", agent_id=3, user_id="cust_1")

        assert page.data[0].agent_id == 3
        assert "scope=teammate" in responses.calls[0].request.url
        assert "agent_id=3" in responses.calls[0].request.url
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_get_returns_content(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/documents/7",
            json={**self.document, "content": "# Report"},
            status=200,
        )

        document = Documents(http).get(7, user_id="cust_1")

        assert document.content == "# Report"
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_update_sends_only_changed_metadata(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/documents/7",
            json={**self.document, "name": "report"},
            status=200,
        )

        document = Documents(http).update(7, name="report", user_id="cust_1")

        assert document.name == "report"
        assert json.loads(responses.calls[0].request.body) == {"name": "report"}
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_update_archives_and_restores(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/documents/7",
            json={**self.document, "archived_at": "2026-12-19T09:00:00Z"},
            status=200,
        )

        archived = Documents(http).update(7, archived=True)
        Documents(http).update(7, archived=False)

        assert archived.archived_at == "2026-12-19T09:00:00Z"
        assert json.loads(responses.calls[0].request.body) == {"archived": True}
        assert json.loads(responses.calls[1].request.body) == {"archived": False}

    @responses.activate
    def test_list_asks_for_archived_only_when_told(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/documents",
            json={"data": [self.document], "has_more": False},
            status=200,
        )

        Documents(http).list(scope="company")
        Documents(http).list(scope="company", include_archived=True)

        assert "include_archived" not in responses.calls[0].request.url
        assert "include_archived=true" in responses.calls[1].request.url.lower()

    def test_update_needs_something_to_change(self, http):
        with pytest.raises(ValueError, match="archived"):
            Documents(http).update(7)

    @responses.activate
    def test_delete_sends_user_id(self, http):
        responses.add(responses.DELETE, f"{BASE}/documents/7", status=204)

        Documents(http).delete(7, user_id="cust_1")

        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_list_carries_the_opening_text(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/documents",
            json={
                "data": [{**self.document, "preview": "# Report\nFirst line"}],
                "has_more": False,
            },
            status=200,
        )

        page = Documents(http).list(scope="company")

        assert page.data[0].preview == "# Report\nFirst line"

    @responses.activate
    def test_download_sends_format_and_returns_bytes(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/documents/7/download",
            body=b"<html>slides</html>",
            status=200,
            content_type="text/html",
        )

        body = Documents(http).download(7, format="html", user_id="cust_1")

        assert body == b"<html>slides</html>"
        assert "format=html" in responses.calls[0].request.url
        assert "user_id=cust_1" in responses.calls[0].request.url


class TestGroups:
    group: ClassVar[dict] = {
        "id": 3,
        "name": "Google",
        "parent_id": 2,
        "path": [{"id": 1, "name": "Marketing"}, {"id": 2, "name": "Paid Ads"}],
        "display_order": 0,
        "user_id": None,
        "visibility": "personal",
        "can_manage": True,
        "can_leave": False,
        "created_at": "2026-09-06T10:00:00Z",
        "updated_at": None,
    }

    @responses.activate
    def test_create_sends_parent_and_parses_recursive_access_fields(self, http):
        responses.add(responses.POST, f"{BASE}/groups", json=self.group, status=201)

        group = Groups(http).create(name="Google", parent_id=2)

        assert json.loads(responses.calls[0].request.body) == {"name": "Google", "parent_id": 2}
        assert group.parent_id == 2
        assert [part.name for part in group.path] == ["Marketing", "Paid Ads"]
        assert group.can_manage is True
        assert group.can_leave is False

    @responses.activate
    def test_update_parent_explicit_none_moves_to_root_and_omit_leaves_unchanged(self, http):
        responses.add(responses.PATCH, f"{BASE}/groups/3", json={**self.group, "parent_id": None})
        responses.add(responses.PATCH, f"{BASE}/groups/3", json=self.group)

        Groups(http).update(3, parent_id=None)
        Groups(http).update(3, name="Google")

        assert json.loads(responses.calls[0].request.body) == {"parent_id": None}
        assert json.loads(responses.calls[1].request.body) == {"name": "Google"}

    @responses.activate
    def test_membership_calls_are_account_scoped_and_parse_inheritance(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/groups/3/members",
            json={
                "data": [
                    {
                        "member_id": 9,
                        "name": "Ada",
                        "email": "ada@example.com",
                        "role": "runner",
                        "inherited": True,
                        "inherited_from_group_id": 1,
                        "inherited_from_group_name": "Marketing",
                        "can_remove": False,
                    }
                ],
                "has_more": False,
            },
        )
        responses.add(
            responses.PATCH,
            f"{BASE}/groups/3/members/9",
            json={
                "member_id": 9,
                "name": "Ada",
                "email": "ada@example.com",
                "role": "editor",
                "inherited": False,
                "inherited_from_group_id": None,
                "inherited_from_group_name": None,
                "can_remove": True,
            },
        )
        responses.add(responses.DELETE, f"{BASE}/groups/3/members/9", status=204)

        page = Groups(http).members(3)
        updated = Groups(http).update_member(3, 9, role="editor")
        Groups(http).remove_member(3, 9)

        assert page.data[0].member_id == 9
        assert page.data[0].role == "runner"
        assert page.data[0].inherited is True
        assert page.data[0].inherited_from_group_name == "Marketing"
        assert updated.role == "editor"
        assert [call.request.url for call in responses.calls] == [
            f"{BASE}/groups/3/members",
            f"{BASE}/groups/3/members/9",
            f"{BASE}/groups/3/members/9",
        ]
        assert responses.calls[1].request.body == b'{"role": "editor"}'

    @responses.activate
    def test_invitation_lifecycle_uses_account_scope_routes(self, http):
        invite = {
            "id": 11,
            "email": "sam@example.com",
            "role": "editor",
            "status": "pending",
            "created_at": "2026-09-06T10:00:00Z",
            "expires_at": "2026-09-13T10:00:00Z",
            "email_sent": None,
        }
        responses.add(
            responses.GET,
            f"{BASE}/groups/3/invites",
            json={"data": [invite], "has_more": False},
        )
        responses.add(responses.POST, f"{BASE}/groups/3/invites", json=invite, status=201)
        responses.add(responses.DELETE, f"{BASE}/groups/invites/11", status=204)
        responses.add(
            responses.GET,
            f"{BASE}/groups/invites/token%20value",
            json={
                "group_name": "Google",
                "inviter_name": "Lin",
                "email": "sam@example.com",
                "valid": True,
                "matches_current_user": True,
                "requires_verification": False,
                "role": "runner",
            },
        )
        responses.add(responses.POST, f"{BASE}/groups/invites/accept", json=self.group)

        assert Groups(http).invites(3).data[0].email_sent is None
        created = Groups(http).invite(3, email="sam@example.com")
        assert created.id == 11
        assert created.role == "editor"
        Groups(http).cancel_invite(11)
        preview = Groups(http).preview_invite("token value")
        assert preview.group_name == "Google"
        assert preview.role == "runner"
        assert Groups(http).accept_invite("token value").id == 3

        assert [call.request.url for call in responses.calls] == [
            f"{BASE}/groups/3/invites",
            f"{BASE}/groups/3/invites",
            f"{BASE}/groups/invites/11",
            f"{BASE}/groups/invites/token%20value",
            f"{BASE}/groups/invites/accept",
        ]
        assert responses.calls[1].request.body == b'{"email": "sam@example.com", "role": "editor"}'
        assert responses.calls[4].request.body == b'{"token": "token value"}'

    @responses.activate
    def test_invite_preserves_an_explicit_role(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/groups/3/invites",
            json={
                "id": 12,
                "email": "sam@example.com",
                "role": "runner",
                "status": "pending",
                "created_at": "2026-09-06T10:00:00Z",
                "expires_at": "2026-09-13T10:00:00Z",
                "email_sent": True,
            },
            status=201,
        )

        invite = Groups(http).invite(3, email="sam@example.com", role="runner")

        assert invite.role == "runner"
        assert responses.calls[0].request.body == b'{"email": "sam@example.com", "role": "runner"}'

    @responses.activate
    def test_share_sends_visibility_and_user_id(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/groups/1/share",
            json={
                "visibility": "organization",
                "updated": [42],
                "skipped": [{"agent_id": 7, "reason": "unchanged"}],
            },
            status=200,
        )

        result = Groups(http).share(1, visibility="organization", user_id="cust_1")

        assert result.visibility == "organization"
        assert result.updated == [42]
        assert result.skipped[0].agent_id == 7
        assert result.skipped[0].reason == "unchanged"
        assert "user_id=cust_1" in responses.calls[0].request.url
        assert json.loads(responses.calls[0].request.body) == {"visibility": "organization"}

    @responses.activate
    def test_update_display_order_explicit_none_clears(self, http):
        """display_order=None must send JSON null so the API can clear ordering."""
        responses.add(
            responses.PATCH,
            f"{BASE}/groups/1",
            json={"id": 1, "name": "Growth", "display_order": None},
            status=200,
        )
        responses.add(
            responses.PATCH,
            f"{BASE}/groups/1",
            json={"id": 1, "name": "Growth", "display_order": 3},
            status=200,
        )

        Groups(http).update(1, display_order=None)
        assert json.loads(responses.calls[0].request.body) == {"display_order": None}

        Groups(http).update(1, name="Growth")
        assert "display_order" not in json.loads(responses.calls[1].request.body)

    @responses.activate
    def test_update_display_order_zero_is_sent(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/groups/1",
            json={"id": 1, "name": "Growth", "display_order": 0},
            status=200,
        )
        Groups(http).update(1, display_order=0)
        assert json.loads(responses.calls[0].request.body) == {"display_order": 0}


class TestMemories:
    @responses.activate
    def test_auto_paging_iter(self, http):
        """Memories.list() must support auto_paging_iter across pages."""
        page1 = {
            "data": [{"id": 1, "content": "a", "user_id": "u1", "source": "api", "created_at": ""}],
            "has_more": True,
        }
        page2 = {
            "data": [{"id": 2, "content": "b", "user_id": "u1", "source": "api", "created_at": ""}],
            "has_more": False,
        }
        responses.add(responses.GET, f"{BASE}/memories/", json=page1, status=200)
        responses.add(responses.GET, f"{BASE}/memories/", json=page2, status=200)

        page = Memories(http).list(user_id="u1")
        items = list(page.auto_paging_iter())
        assert len(items) == 2
        assert items[0].content == "a"
        assert items[1].content == "b"
        # Second request should have starting_after=1
        assert "starting_after=1" in responses.calls[1].request.url


# ── Permissions ─────────────────────────────────────────────────────


class TestPermissions:
    @responses.activate
    def test_auto_paging_iter(self, http):
        """Permissions.list() must support auto_paging_iter across pages."""
        page1 = {
            "data": [{"id": 10, "user_id": "u1", "tool_name": "bash", "created_at": ""}],
            "has_more": True,
        }
        page2 = {
            "data": [{"id": 11, "user_id": "u1", "tool_name": "gmail", "created_at": ""}],
            "has_more": False,
        }
        responses.add(responses.GET, f"{BASE}/permissions/", json=page1, status=200)
        responses.add(responses.GET, f"{BASE}/permissions/", json=page2, status=200)

        page = Permissions(http).list(user_id="u1")
        items = list(page.auto_paging_iter())
        assert len(items) == 2
        assert items[0].tool_name == "bash"
        assert items[1].tool_name == "gmail"
        assert "starting_after=10" in responses.calls[1].request.url


class TestBridges:
    @responses.activate
    def test_create_returns_secret_once_never_password(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/bridges",
            json={
                "id": 5,
                "name": "my mac",
                "server_url": "https://bb.example.com",
                "status": "active",
                "created_at": "2026-05-29T00:00:00Z",
                "webhook_secret": "whsec_once",
            },
            status=201,
        )
        bridge = Bridges(http).create(
            server_url="https://bb.example.com", password="pw", name="my mac"
        )
        body = json.loads(responses.calls[0].request.body)
        assert body == {"name": "my mac", "server_url": "https://bb.example.com", "password": "pw"}
        assert bridge.id == 5
        assert bridge.webhook_secret == "whsec_once"
        # password is never present on the returned object
        assert not hasattr(bridge, "password")

    @responses.activate
    def test_create_with_owner_handle_and_connection_result(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/bridges",
            json={
                "id": 6,
                "name": "my mac",
                "server_url": "https://bb.example.com",
                "status": "active",
                "created_at": "2026-05-29T00:00:00Z",
                "owner_handle": "+15550001111",
                "webhook_secret": "whsec_once",
                "connection_ok": True,
                "connection_error": None,
            },
            status=201,
        )
        bridge = Bridges(http).create(
            server_url="https://bb.example.com", password="pw", owner_handle="+15550001111"
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["owner_handle"] == "+15550001111"
        assert bridge.owner_handle == "+15550001111"
        assert bridge.connection_ok is True

    @responses.activate
    def test_test_endpoint(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/bridges/5/test",
            json={"ok": False, "detail": "BlueBubbles connection check failed (HTTP 401)"},
            status=200,
        )
        result = Bridges(http).test(5)
        assert result["ok"] is False
        assert "401" in result["detail"]
        assert responses.calls[0].request.method == "POST"

    @responses.activate
    def test_list(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/bridges",
            json={
                "data": [
                    {
                        "id": 1,
                        "name": "a",
                        "server_url": "https://a",
                        "status": "active",
                        "created_at": "2026-05-29T00:00:00Z",
                    }
                ]
            },
            status=200,
        )
        bridges = Bridges(http).list()
        assert len(bridges) == 1
        assert bridges[0].id == 1
        assert bridges[0].webhook_secret is None  # not returned on list

    @responses.activate
    def test_rotate_secret_returns_new_secret(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/bridges/5/rotate-secret",
            json={
                "id": 5,
                "name": "m",
                "server_url": "https://a",
                "status": "active",
                "created_at": "2026-05-29T00:00:00Z",
                "webhook_secret": "whsec_new",
            },
            status=200,
        )
        bridge = Bridges(http).rotate_secret(5)
        assert bridge.webhook_secret == "whsec_new"

    @responses.activate
    def test_update_sends_only_provided(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/bridges/5",
            json={
                "id": 5,
                "name": "renamed",
                "server_url": "https://a",
                "status": "disabled",
                "created_at": "2026-05-29T00:00:00Z",
            },
            status=200,
        )
        Bridges(http).update(5, name="renamed", status="disabled")
        body = json.loads(responses.calls[0].request.body)
        assert body == {"name": "renamed", "status": "disabled"}

    @responses.activate
    def test_delete(self, http):
        responses.add(responses.DELETE, f"{BASE}/bridges/5", status=204)
        Bridges(http).delete(5)
        assert responses.calls[0].request.method == "DELETE"

    @responses.activate
    def test_teammate_create_includes_bridge_fields(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/agents/",
            json={
                "id": 9,
                "name": "bot",
                "inbound_imessage_enabled": True,
                "imessage_chat_guid": "g",
                "bridge_id": 5,
                "allowed_imessage_senders": ["+15551231234"],
            },
            status=201,
        )
        tm = Teammates(http).create(
            name="bot",
            inbound_imessage_enabled=True,
            imessage_chat_guid="g",
            bridge_id=5,
            allowed_imessage_senders=["+15551231234"],
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["bridge_id"] == 5
        assert body["allowed_imessage_senders"] == ["+15551231234"]
        assert tm.bridge_id == 5
        assert tm.allowed_imessage_senders == ["+15551231234"]


class TestTeammateDocuments:
    @responses.activate
    def test_list_documents(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/agents/1/documents",
            json={
                "data": [
                    {
                        "id": 3,
                        "name": "latest-report",
                        "summary": "Weekly PPC report",
                        "mime_type": "text/markdown",
                        "size_bytes": 2048,
                        "source": "agent",
                    }
                ],
                "has_more": False,
            },
        )
        docs = Teammates(http).list_documents(1)
        assert len(docs) == 1
        assert docs[0].name == "latest-report"
        assert docs[0].content is None

    @responses.activate
    def test_get_document(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/agents/1/documents/latest-report",
            json={
                "id": 3,
                "name": "latest-report",
                "summary": "Weekly PPC report",
                "mime_type": "text/markdown",
                "size_bytes": 2048,
                "source": "agent",
                "content": "# Report",
            },
        )
        doc = Teammates(http).get_document(1, "latest-report")
        assert doc.content == "# Report"


class TestTaskTriggerUpdate:
    @responses.activate
    def test_pause_schedule_trigger(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/10/triggers/5",
            json={"id": 5, "type": "schedule", "enabled": False, "cron": "0 9 * * *"},
        )
        t = TaskTriggers(http).update(10, 5, enabled=False)
        assert isinstance(t, Trigger)
        assert t.enabled is False
        assert json.loads(responses.calls[0].request.body) == {"enabled": False}

    @responses.activate
    def test_reshape_schedule_trigger(self, http):
        responses.add(
            responses.PATCH,
            f"{BASE}/tasks/10/triggers/5",
            json={"id": 5, "type": "schedule", "enabled": True, "cron": "0 18 * * 5"},
        )
        TaskTriggers(http).update(10, 5, cron="0 18 * * 5", timezone="Europe/Copenhagen")
        body = json.loads(responses.calls[0].request.body)
        assert body == {"cron": "0 18 * * 5", "timezone": "Europe/Copenhagen"}


class TestRunsWithFiles:
    @responses.activate
    def test_create_with_files_uses_multipart(self, http):
        responses.add(
            responses.POST, f"{BASE}/runs/with-files", json={"id": 9, "status": "running"}
        )
        run = Runs(http).create(
            message="Summarize this",
            teammate_id=1,
            stream=False,
            files=[("data.csv", b"a,b\n1,2\n")],
        )
        assert isinstance(run, Run)
        req = responses.calls[0].request
        assert "multipart/form-data" in req.headers["Content-Type"]
        body = req.body if isinstance(req.body, bytes) else req.body.encode()
        assert b'name="payload"' in body
        assert b'"message": "Summarize this"' in body
        assert b"data.csv" in body
        assert b"a,b" in body

    @responses.activate
    def test_create_without_files_stays_json(self, http):
        responses.add(responses.POST, f"{BASE}/runs/", json={"id": 9, "status": "running"})
        Runs(http).create(message="Hi", teammate_id=1, stream=False)
        assert responses.calls[0].request.headers["Content-Type"] == "application/json"


class TestToFilePart:
    def test_path_string_reads_bytes(self, tmp_path):
        from m8tes._resources.runs import _to_file_part

        p = tmp_path / "report.csv"
        p.write_bytes(b"a,b\n1,2\n")
        name, content, ctype = _to_file_part(str(p))
        assert name == "report.csv"
        assert content == b"a,b\n1,2\n"
        assert ctype == "text/csv"  # untyped parts are rejected by the API (2026-08-16)

    def test_file_object_is_materialized(self, tmp_path):
        """File objects are read once so HTTP retries re-send identical bytes."""
        from m8tes._resources.runs import _to_file_part

        p = tmp_path / "note.txt"
        p.write_bytes(b"hello")
        with open(p, "rb") as fh:
            name, content, ctype = _to_file_part(fh)
        assert name == "note.txt"
        assert content == b"hello"
        assert ctype == "text/plain"

    def test_unknown_extension_defaults_to_octet_stream(self):
        from m8tes._resources.runs import _to_file_part

        assert _to_file_part(("blob.unknownext", b"x"))[2] == "application/octet-stream"

    def test_four_tuple_passes_through_untouched(self):
        """requests accepts (name, content, type, headers) 4-tuples; the typing
        shim must not demote them (2026-08-16 review)."""
        from m8tes._resources.runs import _to_file_part

        part = ("a.bin", b"x", "application/x-own", {"X-Part": "1"})
        assert _to_file_part(part) == part

    def test_tuple_gains_a_content_type(self):
        """(name, bytes) pairs are typed on the way through — untyped multipart
        parts are rejected by the API with "Invalid type: None" (2026-08-16
        executable-docs gate). Explicit 3-tuples still pass through untouched."""
        from m8tes._resources.runs import _to_file_part

        assert _to_file_part(("x.bin", b"\x00")) == ("x.bin", b"\x00", "application/octet-stream")
        assert _to_file_part(("x.bin", b"\x00", "application/x-own")) == (
            "x.bin",
            b"\x00",
            "application/x-own",
        )


class TestAppTools:
    """apps.list_tools — the tools half of app discovery."""

    @responses.activate
    def test_list_tools_keeps_side_effect_and_approval_as_separate_verdicts(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/apps/github/tools",
            json={
                "data": [
                    {
                        "slug": "GITHUB_LIST_REPOSITORIES",
                        "name": "List repos",
                        "description": "Lists repos",
                        "read_only": True,
                        "approval_mode": "never",
                    },
                    {
                        "slug": "GITHUB_CREATE_AN_ISSUE_COMMENT",
                        "name": "Comment",
                        "read_only": False,
                        "approval_mode": "always",
                    },
                    {
                        "slug": "GITHUB_DELETE_REPO",
                        "name": "Delete repo",
                        "read_only": False,
                        "approval_mode": "always",
                    },
                ],
                "has_more": False,
            },
        )
        page = Apps(http).list_tools("github")
        assert isinstance(page, SyncPage)
        assert page.has_more is False
        assert [t.read_only for t in page.data] == [True, False, False]
        assert [t.approval_mode for t in page.data] == ["never", "always", "always"]
        assert page.data[2].description is None
        assert responses.calls[0].request.url.endswith("/apps/github/tools")


class TestChannels:
    @responses.activate
    def test_list_install_links_and_upsert(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/channels",
            json={
                "data": [
                    {
                        "channel": "slack",
                        "branded": False,
                        "identity_id": None,
                        "client_id": "cid-global",
                        "events_url": "https://www.m8tes.ai/api/v1/webhooks/inbound/slack",
                        "actions_url": "https://www.m8tes.ai/api/v1/webhooks/slack/actions",
                    }
                ],
                "has_more": False,
            },
        )
        responses.add(
            responses.GET,
            f"{BASE}/channels/install-links",
            json={"slack": {"authorization_url": "https://slack.com/oauth/v2/authorize?x=1"}},
        )
        responses.add(
            responses.PUT,
            f"{BASE}/channels/identities",
            json={
                "channel": "slack",
                "branded": True,
                "identity_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "client_id": "cid-custom",
                "events_url": (
                    "https://www.m8tes.ai/api/v1/webhooks/inbound/slack/"
                    "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
                ),
                "actions_url": (
                    "https://www.m8tes.ai/api/v1/webhooks/slack/actions/"
                    "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
                ),
            },
        )
        ch = Channels(http)
        page = ch.list()
        assert page.data[0].branded is False
        links = ch.install_links(user_id="cust_123")
        assert "slack.com" in links.slack.authorization_url
        assert "user_id=cust_123" in responses.calls[1].request.url
        branded = ch.upsert_identity(
            channel="slack",
            client_id="cid-custom",
            client_secret="csec",
            signing_secret="sign",
        )
        assert branded.branded is True
        body = json.loads(responses.calls[2].request.body)
        assert body["signing_secret"] == "sign"

        responses.add(
            responses.PUT,
            f"{BASE}/channels/identities",
            json={
                "channel": "github",
                "branded": True,
                "identity_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "client_id": "Iv1.acme",
                "webhook_url": (
                    "https://www.m8tes.ai/api/v1/webhooks/github-app/"
                    "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
                ),
                "github_app_id": "555",
                "github_app_slug": "acme-code",
            },
        )
        gh = ch.upsert_identity(
            channel="github",
            client_id="Iv1.acme",
            client_secret="oauth",
            signing_secret="hook",
            github_app_id="555",
            github_app_slug="acme-code",
            github_private_key="test-github-app-pem-placeholder",
        )
        assert gh.channel == "github"
        assert gh.webhook_url.endswith("/github-app/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        gh_body = json.loads(responses.calls[3].request.body)
        assert gh_body["github_app_slug"] == "acme-code"
        assert gh_body["github_private_key"] == "test-github-app-pem-placeholder"

        responses.add(
            responses.GET,
            f"{BASE}/channels/install-links",
            json={
                "slack": {"authorization_url": "https://slack.com/oauth/v2/authorize?x=1"},
                "github": {"install_url": "https://github.com/apps/acme-code/installations/new"},
            },
        )
        both = ch.install_links()
        assert both.github is not None
        assert "acme-code" in both.github.install_url


class TestGitHubApp:
    @responses.activate
    def test_setup_url_and_clear_identity(self, http):
        from m8tes._resources.github_app import GitHubApp

        responses.add(
            responses.GET,
            f"{BASE}/github-app/setup-url",
            json={"setup_url": "https://api.example/register?state=s&org=acme"},
        )
        responses.add(responses.DELETE, f"{BASE}/github-app/identity", status=204)
        responses.add(
            responses.GET,
            f"{BASE}/github-app/status",
            json={
                "state": "disconnected",
                "repo_count": 0,
                "account_login": None,
                "install_allowed": True,
                "branded": True,
                "app_slug": "acme-code",
                "setup_pending": False,
                "manifest_epoch": 3,
                "mention_handle": "m8tes-ai",
            },
        )
        responses.add(
            responses.POST,
            f"{BASE}/github-app/complete-setup",
            json={"install_url": "https://github.com/apps/acme-code/installations/new"},
        )
        gh = GitHubApp(http)
        assert "org=acme" in gh.setup_url(org="acme", cancel_epoch=2)
        assert "org=acme" in responses.calls[0].request.url
        assert "cancel_epoch=2" in responses.calls[0].request.url
        assert "acme-code" in gh.complete_setup(ticket="tix")
        gh.clear_identity()
        assert responses.calls[2].request.method == "DELETE"
        status = gh.status()
        assert status.branded is True
        assert status.app_slug == "acme-code"
        assert status.manifest_epoch == 3
        assert status.mention_handle == "m8tes-ai"


class TestSubresourceScopeForwarding:
    """Every sub-resource method that gained `user_id` (2026-08-16 scope fix) must
    put it on the WIRE as a query param — the endpoint enforces it there, so a
    dropped `params=` silently strips the tenant boundary from the call while
    every test that omits user_id stays green. One test per resource family,
    asserting the recorded request's params, same shape as the by-id family."""

    @responses.activate
    def test_agent_subresources_forward_user_id(self, http):
        t = Teammates(http)
        responses.add(responses.POST, f"{BASE}/agents/1/reset", json={"reset_fields": []})
        responses.add(
            responses.POST, f"{BASE}/agents/1/webhook", json={"enabled": True, "url": "u"}
        )
        responses.add(
            responses.PATCH, f"{BASE}/agents/1/webhook", json={"enabled": False, "url": "u"}
        )
        responses.add(responses.DELETE, f"{BASE}/agents/1/webhook", status=204)
        responses.add(
            responses.POST, f"{BASE}/agents/1/email-inbox", json={"enabled": True, "address": "a@b"}
        )
        responses.add(responses.DELETE, f"{BASE}/agents/1/email-inbox", status=204)
        responses.add(
            responses.POST, f"{BASE}/agents/1/fetchmail", json={"enabled": True, "address": "a@b"}
        )
        responses.add(responses.DELETE, f"{BASE}/agents/1/fetchmail", status=204)

        t.reset(1, user_id="alice")
        t.enable_webhook(1, user_id="alice")
        t.set_webhook_enabled(1, enabled=False, user_id="alice")
        t.disable_webhook(1, user_id="alice")
        t.enable_email_inbox(1, user_id="alice")
        t.disable_email_inbox(1, user_id="alice")
        t.enable_fetchmail(1, user_id="alice")
        t.disable_fetchmail(1, user_id="alice")
        for call in responses.calls:
            assert call.request.params.get("user_id") == "alice", call.request.url

    @responses.activate
    def test_task_subresources_forward_user_id(self, http):
        tasks = Tasks(http)
        responses.add(responses.POST, f"{BASE}/tasks/1/webhook", json={"enabled": True, "url": "u"})
        responses.add(
            responses.PATCH, f"{BASE}/tasks/1/webhook", json={"enabled": False, "url": "u"}
        )
        responses.add(responses.DELETE, f"{BASE}/tasks/1/webhook", status=204)
        trig = {"id": "schedule_1", "type": "schedule", "enabled": True}
        responses.add(responses.POST, f"{BASE}/tasks/1/triggers/", json=trig)
        responses.add(responses.GET, f"{BASE}/tasks/1/triggers/", json={"data": [trig]})
        responses.add(responses.PATCH, f"{BASE}/tasks/1/triggers/schedule_1", json=trig)
        responses.add(responses.DELETE, f"{BASE}/tasks/1/triggers/schedule_1", status=204)

        tasks.enable_webhook(1, user_id="alice")
        tasks.set_webhook_enabled(1, enabled=False, user_id="alice")
        tasks.disable_webhook(1, user_id="alice")
        tasks.triggers.create(1, type="schedule", cron="0 9 * * 1", user_id="alice")
        tasks.triggers.list(1, user_id="alice")
        tasks.triggers.update(1, "schedule_1", enabled=False, user_id="alice")
        tasks.triggers.delete(1, "schedule_1", user_id="alice")
        for call in responses.calls:
            assert call.request.params.get("user_id") == "alice", call.request.url

    @responses.activate
    def test_omitted_user_id_sends_no_param(self, http):
        # The operator view must stay the default: no user_id kwarg → no query param.
        responses.add(
            responses.POST, f"{BASE}/agents/1/webhook", json={"enabled": True, "url": "u"}
        )
        Teammates(http).enable_webhook(1)
        assert "user_id" not in responses.calls[0].request.params


class TestWebhooksEndUserScope:
    """Outbound webhook CRUD must forward user_id so end-user isolation is reachable."""

    @responses.activate
    def test_create_sends_user_id_in_body(self, http):
        responses.add(
            responses.POST,
            f"{BASE}/webhooks/",
            json={
                "id": 1,
                "url": "https://example.com/h",
                "events": ["run.completed"],
                "secret": "s",
                "active": True,
                "user_id": "eu_alice",
                "created_at": "2026-01-01T00:00:00Z",
            },
            status=201,
        )
        wh = Webhooks(http).create(
            url="https://example.com/h", events=["run.completed"], user_id="eu_alice"
        )
        assert wh.user_id == "eu_alice"
        body = json.loads(responses.calls[0].request.body)
        assert body["user_id"] == "eu_alice"

    @responses.activate
    def test_get_update_delete_list_forward_user_id(self, http):
        payload = {
            "id": 2,
            "url": "https://example.com/h",
            "events": ["run.completed"],
            "secret": "abcd...",
            "active": True,
            "user_id": "eu_alice",
            "created_at": "2026-01-01T00:00:00Z",
        }
        responses.add(responses.GET, f"{BASE}/webhooks/2", json=payload)
        responses.add(responses.PATCH, f"{BASE}/webhooks/2", json=payload)
        responses.add(responses.DELETE, f"{BASE}/webhooks/2", status=204)
        responses.add(
            responses.GET,
            f"{BASE}/webhooks/",
            json={"data": [payload], "has_more": False},
        )
        responses.add(
            responses.GET,
            f"{BASE}/webhooks/2/deliveries",
            json={"data": [], "has_more": False},
        )

        wh = Webhooks(http)
        wh.get(2, user_id="eu_alice")
        wh.update(2, active=False, user_id="eu_alice")
        wh.delete(2, user_id="eu_alice")
        wh.list(user_id="eu_alice")
        wh.list_deliveries(2, user_id="eu_alice")
        for call in responses.calls:
            assert call.request.params.get("user_id") == "eu_alice", call.request.url


class TestArtifacts:
    artifact: ClassVar[dict] = {
        "id": 7,
        "name": "latest-report.md",
        "mime_type": "text/markdown",
        "size_bytes": 12,
        "version": 2,
        "run_id": 42,
        "task_id": 5,
        "agent_id": 3,
        "user_id": "cust_1",
        "share_url": None,
        "content_url": "https://api.m8tes.ai/api/v2/artifacts/7/content",
        "created_at": "2026-08-27T09:00:00Z",
    }

    @responses.activate
    def test_create_posts_run_and_filename(self, http):
        responses.add(responses.POST, f"{BASE}/artifacts", json=self.artifact, status=201)
        artifact = Artifacts(http).create(run_id=42, filename="latest-report.md")
        assert artifact.version == 2
        assert artifact.share_url is None
        assert json.loads(responses.calls[0].request.body) == {
            "run_id": 42,
            "filename": "latest-report.md",
        }

    @responses.activate
    def test_list_sends_filters_and_user_id(self, http):
        responses.add(
            responses.GET,
            f"{BASE}/artifacts",
            json={"data": [self.artifact], "has_more": False},
            status=200,
        )
        page = Artifacts(http).list(run_id=42, agent_id=3, user_id="cust_1")
        assert page.data[0].id == 7
        url = responses.calls[0].request.url
        assert "run_id=42" in url and "agent_id=3" in url and "user_id=cust_1" in url

    @responses.activate
    def test_get_and_download_carry_user_id(self, http):
        responses.add(responses.GET, f"{BASE}/artifacts/7", json=self.artifact, status=200)
        responses.add(responses.GET, f"{BASE}/artifacts/7/content", body=b"# hi", status=200)
        assert Artifacts(http).get(7, user_id="cust_1").name == "latest-report.md"
        assert Artifacts(http).download(7, user_id="cust_1") == b"# hi"
        assert all("user_id=cust_1" in call.request.url for call in responses.calls)

    @responses.activate
    def test_share_and_unshare(self, http):
        share = {"share_token": "tok", "share_url": "https://www.m8tes.ai/share/artifact/tok"}
        responses.add(responses.POST, f"{BASE}/artifacts/7/share", json=share, status=200)
        responses.add(responses.DELETE, f"{BASE}/artifacts/7/share", status=204)
        assert Artifacts(http).share(7).share_url.endswith("/share/artifact/tok")
        Artifacts(http).unshare(7)
        assert responses.calls[1].request.method == "DELETE"

    @responses.activate
    def test_delete(self, http):
        responses.add(responses.DELETE, f"{BASE}/artifacts/7", status=204)
        Artifacts(http).delete(7, user_id="cust_1")
        assert "user_id=cust_1" in responses.calls[0].request.url

    @responses.activate
    def test_filters_survive_pagination(self, http):
        """Page 2+ must stay inside the same run and end-user partition as page 1."""
        responses.add(
            responses.GET,
            f"{BASE}/artifacts",
            json={"data": [self.artifact], "has_more": True, "next_starting_after": 7},
            status=200,
        )
        responses.add(
            responses.GET, f"{BASE}/artifacts", json={"data": [], "has_more": False}, status=200
        )
        list(
            Artifacts(http)
            .list(run_id=42, agent_id=3, user_id="cust_1", limit=1)
            .auto_paging_iter()
        )
        second = responses.calls[1].request.url
        assert "user_id=cust_1" in second and "run_id=42" in second and "agent_id=3" in second
        assert "starting_after=7" in second and "limit=1" in second


class TestTeams:
    """client.teams — verify paths, payloads, and parsing for the six team operations."""

    _ORG: ClassVar[dict] = {
        "id": 7,
        "name": "Acme",
        "type": "team",
        "my_role": "owner",
        "members": [{"user_id": 1, "email": "o@acme.com", "name": "Owner", "role": "owner"}],
        "invites": [
            {
                "id": 3,
                "email": "c@acme.com",
                "role": "member",
                "status": "pending",
                "expires_at": "2026-09-01T00:00:00Z",
                "created_at": "2026-08-27T00:00:00Z",
                "sensitive_content_warnings": ["credential"],
            }
        ],
    }

    @responses.activate
    def test_list(self, http):
        responses.get(f"{BASE}/teams/", json={"data": [self._ORG], "has_more": False})
        page = Teams(http).list()
        assert isinstance(page, SyncPage) and page.has_more is False
        org = page.data[0]
        assert isinstance(org, TeamOrg) and org.my_role == "owner"
        assert org.members[0].user_id == 1 and org.members[0].role == "owner"
        assert org.invites[0].sensitive_content_warnings == ["credential"]

    @responses.activate
    def test_invite_posts_email_and_role(self, http):
        responses.post(f"{BASE}/teams/7/invites", json=self._ORG["invites"][0], status=201)
        invite = Teams(http).invite(7, email="c@acme.com", role="admin")
        assert isinstance(invite, TeamInvite) and invite.id == 3
        body = json.loads(responses.calls[0].request.body)
        assert body == {"email": "c@acme.com", "role": "admin"}

    @responses.activate
    def test_invite_defaults_to_member(self, http):
        responses.post(f"{BASE}/teams/7/invites", json=self._ORG["invites"][0], status=201)
        Teams(http).invite(7, email="c@acme.com")
        assert json.loads(responses.calls[0].request.body)["role"] == "member"

    @responses.activate
    def test_revoke_invite(self, http):
        responses.delete(f"{BASE}/teams/invites/3", status=204)
        assert Teams(http).revoke_invite(3) is None
        assert responses.calls[0].request.url == f"{BASE}/teams/invites/3"

    @responses.activate
    def test_invite_preview(self, http):
        responses.get(
            f"{BASE}/teams/invites/inv_abc",
            json={
                "organization_name": "Acme",
                "inviter_name": "Owner",
                "email": "c@acme.com",
                "role": "member",
                "valid": True,
                "matches_current_user": False,
            },
        )
        preview = Teams(http).invite_preview("inv_abc")
        assert isinstance(preview, TeamInvitePreview)
        assert preview.valid is True and preview.matches_current_user is False

    @responses.activate
    def test_accept_invite(self, http):
        responses.post(
            f"{BASE}/teams/invites/accept",
            json={"organization_id": 7, "organization_name": "Acme", "role": "member"},
        )
        membership = Teams(http).accept_invite("inv_abc")
        assert isinstance(membership, TeamMembership) and membership.organization_id == 7
        assert json.loads(responses.calls[0].request.body) == {"token": "inv_abc"}

    @responses.activate
    def test_remove_member(self, http):
        responses.delete(f"{BASE}/teams/7/members/42", status=204)
        Teams(http).remove_member(7, 42)
        assert responses.calls[0].request.url == f"{BASE}/teams/7/members/42"

    @responses.activate
    def test_transfer_ownership(self, http):
        responses.post(
            f"{BASE}/teams/7/transfer-ownership",
            json={
                "user_id": 42,
                "email": "c@acme.com",
                "name": "Col",
                "role": "owner",
                "sensitive_content_warnings": ["secret_assignment"],
            },
        )
        owner = Teams(http).transfer_ownership(7, member_id=42)
        assert owner.user_id == 42 and owner.role == "owner"
        assert owner.sensitive_content_warnings == ["secret_assignment"]
        assert json.loads(responses.calls[0].request.body) == {"member_id": 42}

    @responses.activate
    def test_not_found_raises(self, http):
        responses.get(
            f"{BASE}/teams/invites/nope",
            json={"error": {"message": "Not found", "type": "not_found", "code": 404}},
            status=404,
        )
        with pytest.raises(NotFoundError):
            Teams(http).invite_preview("nope")


class TestMcpServersOAuth:
    """Sign-in to an auth_type="oauth2" remote MCP server."""

    _SERVER: ClassVar[dict] = {
        "id": 7,
        "slug": "beehiiv",
        "name": "beehiiv",
        "url": "https://mcp.beehiiv.com/mcp",
        "kind": "mcp_http",
        "auth_type": "oauth2",
        "status": "active",
        "has_secret": True,
        "sign_in_host": "mcp.beehiiv.com",
    }

    @responses.activate
    def test_start_oauth_returns_the_sign_in_link(self, http):
        from m8tes._resources.mcp_servers import McpServers

        responses.add(
            responses.POST,
            f"{BASE}/mcp-servers/7/oauth/start",
            json={
                "authorization_url": "https://mcp.beehiiv.com/authorize?x=1",
                "state": "s",
                "expires_in": 1800,
            },
        )
        link = McpServers(http).start_oauth(7, user_id="cust_1")
        assert link.authorization_url.startswith("https://mcp.beehiiv.com/authorize")
        assert link.state == "s"
        assert responses.calls[0].request.params == {"user_id": "cust_1"}

    @responses.activate
    def test_complete_oauth_sends_code_and_state(self, http):
        from m8tes._resources.mcp_servers import McpServers

        responses.add(responses.POST, f"{BASE}/mcp-servers/7/oauth/complete", json=self._SERVER)
        server = McpServers(http).complete_oauth(7, code="c", state="s")
        assert json.loads(responses.calls[0].request.body) == {"code": "c", "state": "s"}
        assert server.has_secret is True
        assert server.sign_in_host == "mcp.beehiiv.com"

    @responses.activate
    def test_update_visibility_shares_a_tool_with_the_organization(self, http):
        from m8tes._resources.mcp_servers import McpServers

        responses.add(
            responses.PATCH,
            f"{BASE}/mcp-servers/7",
            json={**self._SERVER, "visibility": "organization"},
        )
        server = McpServers(http).update(7, visibility="organization")
        assert json.loads(responses.calls[0].request.body) == {"visibility": "organization"}
        assert server.visibility == "organization"

    @responses.activate
    def test_a_tool_is_personal_unless_the_api_says_otherwise(self, http):
        from m8tes._resources.mcp_servers import McpServers

        responses.add(responses.PATCH, f"{BASE}/mcp-servers/7", json=self._SERVER)
        server = McpServers(http).update(7, name="renamed")
        assert json.loads(responses.calls[0].request.body) == {"name": "renamed"}
        assert server.visibility == "personal"


class TestCustomAuthorship:
    """Who made a skill or tool rides on the resource, so a client can name the agent."""

    _SKILL: ClassVar[dict] = {
        "id": 1,
        "slug": "shared",
        "name": "shared",
        "description": "d",
        "body": "b",
        "scope": "account",
        "status": "active",
        "source": "agent",
        "teammate_id": None,
        "created_by_teammate_id": 7,
        "user_id": None,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    _TOOL: ClassVar[dict] = {
        "id": 2,
        "slug": "daytona-api",
        "name": "daytona-api",
        "url": "https://app.daytona.io/api",
        "kind": "rest_api",
        "auth_type": "bearer",
        "status": "active",
        "created_by_teammate_id": 7,
        "teammate_ids": [7, 9],
    }

    @responses.activate
    def test_skill_names_the_agent_that_wrote_it_even_when_shared(self, http):
        from m8tes._resources.skills import Skills

        responses.get(f"{BASE}/skills", json={"data": [self._SKILL], "has_more": False})
        (skill,) = Skills(http).list()
        assert skill.teammate_id is None  # visible to every agent
        assert skill.created_by_teammate_id == 7  # yet the author is known

    @responses.activate
    def test_tool_carries_its_author_and_the_agents_that_use_it(self, http):
        from m8tes._resources.mcp_servers import McpServers

        responses.get(f"{BASE}/mcp-servers", json={"data": [self._TOOL], "has_more": False})
        (tool,) = McpServers(http).list()
        assert tool.created_by_teammate_id == 7
        assert tool.teammate_ids == [7, 9]

    def test_older_payloads_without_the_fields_still_parse(self):
        from m8tes._types import McpServer, Skill

        skill = Skill.from_dict(
            {k: v for k, v in self._SKILL.items() if k != "created_by_teammate_id"}
        )
        tool = McpServer.from_dict(
            {
                k: v
                for k, v in self._TOOL.items()
                if k not in {"created_by_teammate_id", "teammate_ids"}
            }
        )
        assert skill.created_by_teammate_id is None
        assert tool.created_by_teammate_id is None and tool.teammate_ids == []


class TestSkills:
    """client.skills — custom skill CRUD + slash-invokable listing."""

    _INVOKABLE: ClassVar[dict] = {
        "slug": "make-skill",
        "name": "Make skill",
        "description": "Make a reusable skill from this run",
        "kind": "platform",
    }

    @responses.activate
    def test_list_invokable(self, http):
        from m8tes._resources.skills import Skills
        from m8tes._types import InvokableSkill

        responses.get(
            f"{BASE}/skills/invokable",
            json={"data": [self._INVOKABLE], "has_more": False},
        )
        items = Skills(http).list_invokable()
        assert len(items) == 1
        assert isinstance(items[0], InvokableSkill)
        assert items[0].slug == "make-skill" and items[0].kind == "platform"
        assert responses.calls[0].request.params == {}

    @responses.activate
    def test_list_invokable_keeps_a_repo_skills_kind(self, http):
        """A teammate bound to a repository lists that repository's committed skills."""
        from m8tes._resources.skills import Skills

        responses.get(
            f"{BASE}/skills/invokable",
            json={
                "data": [
                    self._INVOKABLE,
                    {
                        "slug": "investigate",
                        "name": "investigate",
                        "description": "Reproduce first.",
                        "kind": "repo",
                    },
                ],
                "has_more": False,
            },
        )
        items = Skills(http).list_invokable(teammate_id=9)
        assert [(item.slug, item.kind) for item in items] == [
            ("make-skill", "platform"),
            ("investigate", "repo"),
        ]

    @responses.activate
    def test_list_invokable_forwards_teammate_and_user_id(self, http):
        from m8tes._resources.skills import Skills

        responses.get(
            f"{BASE}/skills/invokable",
            json={"data": [], "has_more": False},
        )
        Skills(http).list_invokable(teammate_id=9, user_id="eu_1")
        assert responses.calls[0].request.params == {
            "teammate_id": "9",
            "user_id": "eu_1",
        }

    @responses.activate
    def test_create_sends_skill_fields(self, http):
        from m8tes._resources.skills import Skills
        from m8tes._types import Skill

        responses.post(
            f"{BASE}/skills",
            json={
                "id": 1,
                "slug": "acme-refund",
                "name": "acme refund",
                "description": "d",
                "body": "b",
                "scope": "account",
                "status": "active",
                "source": "user",
                "teammate_id": None,
                "user_id": None,
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            },
            status=201,
        )
        skill = Skills(http).create(name="acme refund", description="d", body="b")
        assert isinstance(skill, Skill) and skill.slug == "acme-refund"
        assert json.loads(responses.calls[0].request.body) == {
            "name": "acme refund",
            "description": "d",
            "body": "b",
            "scope": "account",
        }


# ── Agent requests ──────────────────────────────────────────────────


_AGENT_REQUEST_ROW = {
    "id": 7,
    "run_id": 42,
    "question": "Do the tests pass?",
    "status": "open",
    "created_at": "2026-12-10T12:00:00Z",
}


class TestAgentRequests:
    @responses.activate
    def test_list_sends_status_and_user_id(self, http):
        from m8tes._resources.agent_requests import AgentRequests

        responses.add(
            responses.GET,
            f"{BASE}/agent-requests",
            json={"data": [_AGENT_REQUEST_ROW], "has_more": False},
        )
        page = AgentRequests(http).list(status="all", user_id="alice")
        assert page.data[0].question == "Do the tests pass?"
        url = responses.calls[0].request.url
        assert "status=all" in url and "user_id=alice" in url

    @responses.activate
    def test_auto_paging_keeps_the_filters(self, http):
        from m8tes._resources.agent_requests import AgentRequests

        first = {**_AGENT_REQUEST_ROW, "id": 9}
        responses.add(
            responses.GET,
            f"{BASE}/agent-requests",
            json={"data": [first], "has_more": True, "next_starting_after": 9},
        )
        responses.add(
            responses.GET,
            f"{BASE}/agent-requests",
            json={"data": [_AGENT_REQUEST_ROW], "has_more": False},
        )
        page = AgentRequests(http).list(status="answered", user_id="alice", limit=1)
        assert [r.id for r in page.auto_paging_iter()] == [9, 7]
        second = responses.calls[1].request.url
        assert "starting_after=9" in second and "user_id=alice" in second
        assert "status=answered" in second and "limit=1" in second

    @responses.activate
    def test_answer_posts_the_answer_and_scope(self, http):
        from m8tes._resources.agent_requests import AgentRequests

        responses.add(
            responses.POST,
            f"{BASE}/agent-requests/7/answer",
            json={
                **_AGENT_REQUEST_ROW,
                "status": "answered",
                "answer": "Yes",
                "delivery": "queued",
            },
        )
        req = AgentRequests(http).answer(7, answer="Yes", user_id="alice")
        assert req.status == "answered" and req.delivery == "queued"
        call = responses.calls[0].request
        assert json.loads(call.body) == {"answer": "Yes"}
        assert "user_id=alice" in call.url

    @responses.activate
    def test_create_and_get(self, http):
        from m8tes._resources.agent_requests import AgentRequests

        responses.add(responses.POST, f"{BASE}/agent-requests", json=_AGENT_REQUEST_ROW, status=201)
        responses.add(responses.GET, f"{BASE}/agent-requests/7", json=_AGENT_REQUEST_ROW)
        made = AgentRequests(http).create(run_id=42, question="Do the tests pass?", options=["Yes"])
        assert json.loads(responses.calls[0].request.body) == {
            "run_id": 42,
            "question": "Do the tests pass?",
            "options": ["Yes"],
        }
        assert AgentRequests(http).get(made.id).run_id == 42

"""Tests for from_dict() edge cases — None handling, defaults, minimal payloads."""

from m8tes._types import (
    App,
    AppConnectionInitiation,
    AppConnectionResult,
    AppTriggerType,
    AuditLog,
    Memory,
    PermissionPolicy,
    PermissionRequest,
    Run,
    RunFile,
    Task,
    Teammate,
    TeammateWebhook,
    Trigger,
    Webhook,
    WebhookDelivery,
)


def test_a_run_carries_the_last_message_a_person_sent():
    run = {"id": 1, "teammate_id": 2, "status": "failed", "last_message": "summarize my tickets"}
    assert Run.from_dict(run).last_message == "summarize my tickets"


class TestTeammateFromDict:
    def test_minimal(self):
        """Minimal dict with only required fields."""
        t = Teammate.from_dict({"id": 1, "name": "Bot"})
        assert t.id == 1
        assert t.name == "Bot"
        assert t.instructions is None
        assert t.tools == []
        assert t.role is None
        assert t.user_id is None
        assert t.metadata is None
        assert t.default_permission_mode == "autonomous"
        assert t.status == "enabled"
        assert t.created_at == ""

    def test_full(self):
        """All fields populated."""
        t = Teammate.from_dict(
            {
                "id": 1,
                "name": "Bot",
                "instructions": "Help",
                "tools": ["gmail"],
                "role": "support",
                "goals": "Resolve",
                "user_id": "u1",
                "metadata": {"k": "v"},
                "allowed_senders": ["@a.com"],
                "default_permission_mode": "approval",
                "status": "disabled",
                "created_at": "2024-01-01",
                "updated_at": "2024-01-02",
            }
        )
        assert t.tools == ["gmail"]
        assert t.allowed_senders == ["@a.com"]
        assert t.default_permission_mode == "approval"
        assert t.updated_at == "2024-01-02"


class TestRunFromDict:
    def test_minimal(self):
        r = Run.from_dict({"id": 1})
        assert r.id == 1
        assert r.status == "running"
        assert r.output is None
        assert r.error is None

    def test_completed(self):
        r = Run.from_dict({"id": 1, "status": "completed", "output": "Done"})
        assert r.output == "Done"

    def test_failed(self):
        r = Run.from_dict({"id": 1, "status": "failed", "error": "Boom"})
        assert r.error == "Boom"

    def test_auto_retry_fields(self):
        """Scheduled-run auto-retry fields parse when present and default when absent."""
        r = Run.from_dict({"id": 1, "auto_retry_count": 2, "next_retry_at": "2026-06-10T08:00:00Z"})
        assert r.auto_retry_count == 2
        assert r.next_retry_at == "2026-06-10T08:00:00Z"
        minimal = Run.from_dict({"id": 2})
        assert minimal.auto_retry_count == 0
        assert minimal.next_retry_at is None


class TestTaskFromDict:
    def test_minimal(self):
        t = Task.from_dict({"id": 1, "teammate_id": 2, "instructions": "Do"})
        assert t.name is None
        assert t.tools == []
        assert t.expected_output is None
        assert t.status == "enabled"

    def test_full(self):
        t = Task.from_dict(
            {
                "id": 1,
                "teammate_id": 2,
                "instructions": "Do",
                "name": "T",
                "tools": ["slack"],
                "expected_output": "PDF",
                "goals": "G",
                "user_id": "u",
                "status": "archived",
                "app_trigger_count": 3,
            }
        )
        assert t.name == "T"
        assert t.tools == ["slack"]
        assert t.app_trigger_count == 3

    def test_app_trigger_count_defaults_to_zero(self):
        t = Task.from_dict({"id": 1, "teammate_id": 2, "instructions": "Do"})
        assert t.app_trigger_count == 0


class TestTriggerFromDict:
    def test_schedule(self):
        t = Trigger.from_dict({"id": 1, "type": "schedule", "cron": "0 9 * * *"})
        assert t.cron == "0 9 * * *"
        assert t.timezone == "UTC"
        assert t.enabled is True

    def test_webhook(self):
        t = Trigger.from_dict({"id": 0, "type": "webhook", "url": "https://example.com"})
        assert t.url == "https://example.com"

    def test_email(self):
        t = Trigger.from_dict({"id": 0, "type": "email", "address": "task@in.m8tes.ai"})
        assert t.address == "task@in.m8tes.ai"

    def test_app_trigger(self):
        t = Trigger.from_dict(
            {"id": 5, "type": "app", "app": "github", "trigger_name": "GITHUB_COMMIT_EVENT"}
        )
        assert t.type == "app"
        assert t.app == "github"
        assert t.trigger_name == "GITHUB_COMMIT_EVENT"


class TestAppTriggerTypeFromDict:
    def test_full(self):
        at = AppTriggerType.from_dict(
            {
                "slug": "GITHUB_COMMIT_EVENT",
                "name": "Commit Event",
                "description": "Fires on push",
                "config": {"repo": "owner/repo"},
            }
        )
        assert at.slug == "GITHUB_COMMIT_EVENT"
        assert at.name == "Commit Event"
        assert at.description == "Fires on push"
        assert at.config == {"repo": "owner/repo"}

    def test_minimal(self):
        at = AppTriggerType.from_dict({"slug": "SLACK_NEW_MESSAGE", "name": "New Message"})
        assert at.description is None
        assert at.config == {}


class TestAppFromDict:
    def test_minimal(self):
        a = App.from_dict({"name": "gmail"})
        assert a.display_name == "gmail"
        assert a.category == "general"
        assert a.connected is False

    def test_full(self):
        a = App.from_dict(
            {"name": "gmail", "display_name": "Gmail", "category": "email", "connected": True}
        )
        assert a.connected is True


class TestAppConnectionInitiationFromDict:
    def test_full(self):
        c = AppConnectionInitiation.from_dict(
            {"authorization_url": "https://auth.com", "connection_id": "c1"}
        )
        assert c.authorization_url == "https://auth.com"
        assert c.connection_id == "c1"


class TestAppConnectionResultFromDict:
    def test_full(self):
        c = AppConnectionResult.from_dict({"status": "connected", "app": "gmail"})
        assert c.status == "connected"
        assert c.app == "gmail"


class TestMemoryFromDict:
    def test_minimal(self):
        m = Memory.from_dict({"id": 1, "content": "Pref"})
        assert m.source == "api"
        assert m.user_id is None


class TestPermissionRequestFromDict:
    def test_minimal(self):
        p = PermissionRequest.from_dict(
            {"request_id": "r1", "tool_name": "gmail", "status": "pending"}
        )
        assert p.tool_input is None
        assert p.resolved_at is None
        assert p.script is None

    def test_gate_context(self):
        p = PermissionRequest.from_dict(
            {
                "request_id": "r1",
                "tool_name": "gmail",
                "status": "pending",
                "mate_name": "Support",
                "task_name": "triage inbox",
                "consequence": "Allows the mate to: Send email.",
            }
        )
        assert (p.mate_name, p.task_name) == ("Support", "triage inbox")
        assert p.consequence == "Allows the mate to: Send email."

    def test_script_identity(self):
        p = PermissionRequest.from_dict(
            {
                "request_id": "r1",
                "tool_name": "mcp__cmcp-1__fetch",
                "status": "pending",
                "script": {
                    "origin": "https://example.com",
                    "sha256": "abc",
                    "preview": "def f():\n  pass",
                },
            }
        )
        assert p.script == {
            "origin": "https://example.com",
            "sha256": "abc",
            "preview": "def f():\n  pass",
        }

    def test_approve_says_when_the_mate_waits_on_the_run_limit(self):
        waiting = PermissionRequest.from_dict(
            {
                "request_id": "r1",
                "tool_name": "gmail",
                "status": "allowed",
                "resumed": False,
                "resume_deferred": "capacity",
            }
        )
        assert waiting.resumed is False
        assert waiting.resume_deferred == "capacity"
        listing = PermissionRequest.from_dict(
            {"request_id": "r1", "tool_name": "gmail", "status": "pending"}
        )
        assert listing.resume_deferred is None


class TestPermissionPolicyFromDict:
    def test_full(self):
        p = PermissionPolicy.from_dict(
            {"id": 1, "user_id": "u1", "tool_name": "gmail", "created_at": "2024-01-01"}
        )
        assert p.user_id == "u1"


class TestWebhookFromDict:
    def test_minimal(self):
        w = Webhook.from_dict({"id": 1, "url": "https://x.com"})
        assert w.events == []
        assert w.secret is None
        assert w.active is True
        assert w.updated_at is None

    def test_full(self):
        w = Webhook.from_dict(
            {
                "id": 1,
                "url": "https://x.com",
                "events": ["run.completed"],
                "secret": "s",
                "active": False,
                "updated_at": "2024-01-02T00:00:00Z",
                "created_at": "2024-01-01",
            }
        )
        assert w.active is False
        assert w.updated_at == "2024-01-02T00:00:00Z"


class TestWebhookDeliveryFromDict:
    def test_full(self):
        d = WebhookDelivery.from_dict(
            {
                "id": 1,
                "webhook_endpoint_id": 10,
                "event_type": "run.completed",
                "event_id": "evt_1",
                "run_id": 42,
                "status": "success",
                "response_status_code": 200,
                "response_body": "OK",
                "attempts": 1,
                "next_retry_at": None,
                "created_at": "2024-01-01",
            }
        )
        assert d.response_status_code == 200

    def test_minimal(self):
        d = WebhookDelivery.from_dict(
            {
                "id": 1,
                "webhook_endpoint_id": 10,
                "event_type": "run.completed",
                "event_id": "evt_1",
                "run_id": 42,
                "status": "pending",
            }
        )
        assert d.attempts == 0
        assert d.response_status_code is None


class TestRunFileFromDict:
    def test_basic(self):
        f = RunFile.from_dict({"name": "report.csv", "size": 1024})
        assert f.name == "report.csv"
        assert f.size == 1024


class TestAuditLogFromDict:
    def test_basic(self):
        log = AuditLog.from_dict(
            {
                "id": 1,
                "method": "GET",
                "path": "/api/v2/runs/",
                "status_code": 200,
                "duration_ms": 12,
                "created_at": "2026-03-05T10:00:00Z",
            }
        )
        assert log.id == 1
        assert log.method == "GET"
        assert log.action is None


class TestTeammateWebhookFromDict:
    def test_enabled(self):
        w = TeammateWebhook.from_dict({"enabled": True, "url": "https://hook.com"})
        assert w.enabled is True
        assert w.url == "https://hook.com"

    def test_disabled(self):
        w = TeammateWebhook.from_dict({"enabled": False})
        assert w.url is None

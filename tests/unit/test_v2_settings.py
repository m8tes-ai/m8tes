"""Tests for v2 account settings resource."""

import json

import responses

from m8tes._http import HTTPClient
from m8tes._resources.settings import Settings
from m8tes._types import AccountSettings

BASE = "https://api.test/v2"


def _http() -> HTTPClient:
    return HTTPClient(api_key="m8_test", base_url=BASE, timeout=5)


@responses.activate
def test_get_settings():
    responses.add(
        responses.GET,
        f"{BASE}/settings/",
        json={"retention_mode": "standard"},
        status=200,
    )

    settings = Settings(_http()).get()

    assert isinstance(settings, AccountSettings)
    assert settings.retention_mode == "standard"


@responses.activate
def test_update_settings_without_changes_sends_empty_body():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"retention_mode": "standard"},
        status=200,
    )

    Settings(_http()).update()

    assert json.loads(responses.calls[0].request.body) == {}


@responses.activate
def test_get_settings_includes_sub_caps():
    responses.add(
        responses.GET,
        f"{BASE}/settings/",
        json={
            "per_end_user_run_limit": 25,
            "per_end_user_cost_limit_cents": 500,
        },
        status=200,
    )

    settings = Settings(_http()).get()

    assert settings.per_end_user_run_limit == 25
    assert settings.per_end_user_cost_limit_cents == 500


@responses.activate
def test_update_sub_caps_set_value():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={
            "per_end_user_run_limit": 25,
            "per_end_user_cost_limit_cents": None,
        },
        status=200,
    )

    settings = Settings(_http()).update(per_end_user_run_limit=25)

    assert settings.per_end_user_run_limit == 25
    assert json.loads(responses.calls[0].request.body) == {"per_end_user_run_limit": 25}


@responses.activate
def test_update_retention_mode():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"retention_mode": "metadata_only"},
        status=200,
    )

    settings = Settings(_http()).update(retention_mode="metadata_only")

    assert settings.retention_mode == "metadata_only"
    assert json.loads(responses.calls[0].request.body) == {"retention_mode": "metadata_only"}


@responses.activate
def test_get_defaults_retention_standard():
    responses.add(
        responses.GET,
        f"{BASE}/settings/",
        json={},  # older backend without the field
        status=200,
    )

    assert Settings(_http()).get().retention_mode == "standard"


@responses.activate
def test_update_sub_cap_clear_sends_explicit_null():
    """Passing None clears the cap (sent as explicit null); omitting would not."""
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={
            "per_end_user_run_limit": None,
            "per_end_user_cost_limit_cents": None,
        },
        status=200,
    )

    Settings(_http()).update(per_end_user_run_limit=None)

    assert json.loads(responses.calls[0].request.body) == {"per_end_user_run_limit": None}


@responses.activate
def test_update_rate_per_minute():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"per_end_user_rate_per_minute": 10, "retention_mode": "standard"},
        status=200,
    )

    settings = Settings(_http()).update(per_end_user_rate_per_minute=10)

    assert settings.per_end_user_rate_per_minute == 10
    assert json.loads(responses.calls[0].request.body) == {"per_end_user_rate_per_minute": 10}


@responses.activate
def test_update_require_end_user_id():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"retention_mode": "standard", "require_end_user_id": True},
    )
    http = HTTPClient(api_key="m8_test", base_url=BASE, timeout=5)
    settings = Settings(http).update(require_end_user_id=True)
    assert settings.require_end_user_id is True
    assert json.loads(responses.calls[0].request.body) == {"require_end_user_id": True}


@responses.activate
def test_update_approval_ping_switches_sends_false():
    """False is the whole point of these switches, so it must reach the wire (not be dropped
    as falsy) and come back on the parsed settings."""
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"approval_email_enabled": False, "approval_slack_enabled": False},
    )
    settings = Settings(_http()).update(approval_email_enabled=False, approval_slack_enabled=False)
    assert json.loads(responses.calls[0].request.body) == {
        "approval_email_enabled": False,
        "approval_slack_enabled": False,
    }
    assert settings.approval_email_enabled is False
    assert settings.approval_slack_enabled is False


def test_approval_ping_switches_default_on_for_older_servers():
    settings = AccountSettings.from_dict({"retention_mode": "standard"})
    assert settings.approval_email_enabled is True
    assert settings.approval_slack_enabled is True


@responses.activate
def test_update_result_switches_sends_false():
    """Same rule as the approval switches: False must reach the wire, not be dropped as falsy."""
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"result_email_enabled": False, "result_slack_enabled": False},
    )
    settings = Settings(_http()).update(result_email_enabled=False, result_slack_enabled=False)
    assert json.loads(responses.calls[0].request.body) == {
        "result_email_enabled": False,
        "result_slack_enabled": False,
    }
    assert settings.result_email_enabled is False
    assert settings.result_slack_enabled is False


def test_result_switches_default_on_for_older_servers():
    settings = AccountSettings.from_dict({"retention_mode": "standard"})
    assert settings.result_email_enabled is True
    assert settings.result_slack_enabled is True
    assert settings.preferred_approval_channel is None
    assert settings.result_notify_channel is None


@responses.activate
def test_update_sends_the_place_to_try_first():
    responses.add(
        responses.PATCH,
        f"{BASE}/settings/",
        json={"preferred_approval_channel": "slack", "result_notify_channel": "slack"},
    )
    settings = Settings(_http()).update(
        preferred_approval_channel="slack", result_notify_channel="slack"
    )
    assert json.loads(responses.calls[0].request.body) == {
        "preferred_approval_channel": "slack",
        "result_notify_channel": "slack",
    }
    assert settings.preferred_approval_channel == "slack"
    assert settings.result_notify_channel == "slack"


@responses.activate
def test_default_effort_is_sent_and_none_clears_it():
    responses.add(responses.PATCH, f"{BASE}/settings/", json={"default_effort": "max"})
    settings = Settings(_http()).update(default_effort="max")
    assert json.loads(responses.calls[0].request.body) == {"default_effort": "max"}
    assert settings.default_effort == "max"

    responses.add(responses.PATCH, f"{BASE}/settings/", json={"default_effort": None})
    cleared = Settings(_http()).update(default_effort=None)
    assert json.loads(responses.calls[1].request.body) == {"default_effort": None}
    assert cleared.default_effort is None


@responses.activate
def test_auto_delete_after_days_is_sent_and_none_turns_it_off():
    responses.add(responses.PATCH, f"{BASE}/settings/", json={"auto_delete_after_days": 30})
    settings = Settings(_http()).update(auto_delete_after_days=30)
    assert json.loads(responses.calls[0].request.body) == {"auto_delete_after_days": 30}
    assert settings.auto_delete_after_days == 30

    responses.add(responses.PATCH, f"{BASE}/settings/", json={"auto_delete_after_days": None})
    cleared = Settings(_http()).update(auto_delete_after_days=None)
    assert json.loads(responses.calls[1].request.body) == {"auto_delete_after_days": None}
    assert cleared.auto_delete_after_days is None


@responses.activate
def test_auto_delete_after_days_is_left_out_when_not_given():
    responses.add(responses.PATCH, f"{BASE}/settings/", json={})
    Settings(_http()).update(retention_mode="standard")
    assert "auto_delete_after_days" not in json.loads(responses.calls[0].request.body)


@responses.activate
def test_default_effort_is_left_out_when_not_given():
    responses.add(responses.PATCH, f"{BASE}/settings/", json={})
    Settings(_http()).update(retention_mode="standard")
    assert json.loads(responses.calls[0].request.body) == {"retention_mode": "standard"}

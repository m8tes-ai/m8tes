"""client.home_brief: the wire shape of each call (path, method, body, user_id)."""

import json

import pytest
import responses

from m8tes._exceptions import ValidationError
from m8tes._http import HTTPClient
from m8tes._resources.home_brief import HomeBrief

BASE = "https://api.m8tes.ai/api/v2"
STATE = {
    "version": 2,
    "can_undo": True,
    "bindings": {"runs.needs_you": {"count": 1, "items": []}},
    "brief": {"headline": "On track", "tiles": [], "prefs": {"hidden": [], "pinned": []}},
    "updated_at": "2026-11-19T10:00:00",
    "author_kind": "lead",
    "author_name": "Lead",
}


@pytest.fixture
def http():
    return HTTPClient(api_key="m8_test", base_url=BASE)


@responses.activate
def test_get_reads_the_brief_and_the_live_numbers(http):
    responses.add(responses.GET, f"{BASE}/home-brief", json=STATE)
    state = HomeBrief(http).get(user_id="cust_1")
    assert state.version == 2 and state.brief["headline"] == "On track"
    assert state.bindings["runs.needs_you"]["count"] == 1
    assert "user_id=cust_1" in responses.calls[0].request.url


@responses.activate
def test_put_sends_the_whole_brief_as_the_body(http):
    responses.add(responses.PUT, f"{BASE}/home-brief", json=STATE)
    HomeBrief(http).put({"headline": "On track", "tiles": []})
    assert json.loads(responses.calls[0].request.body) == {"headline": "On track", "tiles": []}


@responses.activate
def test_a_refused_write_raises_with_the_reasons(http):
    responses.add(
        responses.PUT,
        f"{BASE}/home-brief",
        json={
            "error": {"message": "tiles.0: unknown type", "type": "validation_error", "code": "x"}
        },
        status=422,
    )
    with pytest.raises(ValidationError, match=r"tiles\.0"):
        HomeBrief(http).put({"tiles": [{"id": "a", "type": "chart"}]})


@responses.activate
def test_set_prefs_sends_both_lists(http):
    responses.add(responses.PUT, f"{BASE}/home-brief/prefs", json=STATE)
    HomeBrief(http).set_prefs(hidden=["a"])
    assert json.loads(responses.calls[0].request.body) == {"hidden": ["a"], "pinned": []}


@responses.activate
def test_set_prefs_sends_kept_only_when_given(http):
    responses.add(responses.PUT, f"{BASE}/home-brief/prefs", json=STATE)
    HomeBrief(http).set_prefs(hidden=["a"])
    HomeBrief(http).set_prefs(kept=["a"])
    assert "kept" not in json.loads(responses.calls[0].request.body)
    assert json.loads(responses.calls[1].request.body) == {
        "hidden": [],
        "pinned": [],
        "kept": ["a"],
    }


@responses.activate
def test_rollback_sends_the_version_only_when_given(http):
    responses.add(responses.POST, f"{BASE}/home-brief/rollback", json=STATE)
    HomeBrief(http).rollback()
    HomeBrief(http).rollback(version=3)
    assert json.loads(responses.calls[0].request.body) == {}
    assert json.loads(responses.calls[1].request.body) == {"version": 3}


@responses.activate
def test_versions_lists_newest_first(http):
    row = {
        "version": 2,
        "author_kind": "mate",
        "author_name": "Reliability",
        "note": None,
        "created_at": "2026-11-19T10:00:00",
    }
    responses.add(
        responses.GET, f"{BASE}/home-brief/versions", json={"data": [row], "has_more": False}
    )
    page = HomeBrief(http).versions()
    assert page.data[0].author_name == "Reliability"
    assert page.has_more is False
    assert [v.version for v in page.auto_paging_iter()] == [2]

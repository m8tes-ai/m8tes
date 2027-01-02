"""Tests for the SDK's wipe_workspace_on_finish plumbing on the Teammates resource."""

import json

import responses

from m8tes._http import HTTPClient
from m8tes._resources.teammates import Teammates

BASE = "https://api.test/v2"


def _http() -> HTTPClient:
    return HTTPClient(api_key="m8_test", base_url=BASE, timeout=5)


@responses.activate
def test_create_sends_the_flag_and_parses_it_back():
    responses.add(
        responses.POST,
        f"{BASE}/agents/",
        json={"id": 1, "name": "Bot", "wipe_workspace_on_finish": True},
        status=201,
    )
    tm = Teammates(_http()).create(name="Bot", wipe_workspace_on_finish=True)
    assert tm.wipe_workspace_on_finish is True
    assert json.loads(responses.calls[0].request.body)["wipe_workspace_on_finish"] is True


@responses.activate
def test_an_older_server_means_off():
    responses.add(responses.POST, f"{BASE}/agents/", json={"id": 1, "name": "Bot"}, status=201)
    tm = Teammates(_http()).create(name="Bot")
    assert tm.wipe_workspace_on_finish is False
    assert "wipe_workspace_on_finish" not in json.loads(responses.calls[0].request.body)


@responses.activate
def test_update_sends_false_to_turn_it_off():
    responses.add(
        responses.PATCH,
        f"{BASE}/agents/1",
        json={"id": 1, "name": "Bot", "wipe_workspace_on_finish": False},
    )
    tm = Teammates(_http()).update(1, wipe_workspace_on_finish=False)
    assert tm.wipe_workspace_on_finish is False
    assert json.loads(responses.calls[0].request.body) == {"wipe_workspace_on_finish": False}

"""`max_cost_usd` reaches the API from every method that starts a run."""

import json

import pytest
import responses

from m8tes._http import HTTPClient
from m8tes._resources.runs import Runs
from m8tes._resources.tasks import Tasks

BASE = "https://api.m8tes.ai/v2"
DONE = {"id": 42, "status": "completed", "teammate_id": 1}


def _http() -> HTTPClient:
    return HTTPClient(api_key="m8_test123", base_url=BASE, timeout=10)


STARTS = {
    "runs.create": ("/runs/", lambda **kw: Runs(_http()).create(message="hi", stream=False, **kw)),
    "runs.create_and_wait": (
        "/runs/",
        lambda **kw: Runs(_http()).create_and_wait(message="hi", **kw),
    ),
    "runs.stream_text": (
        "/runs/",
        lambda **kw: list(Runs(_http()).stream_text(message="hi", **kw)),
    ),
    "tasks.run": ("/tasks/7/runs", lambda **kw: Tasks(_http()).run(7, stream=False, **kw)),
    "tasks.run_and_wait": ("/tasks/7/runs", lambda **kw: Tasks(_http()).run_and_wait(7, **kw)),
}


@responses.activate
@pytest.mark.parametrize("name", STARTS)
def test_the_limit_is_sent(name):
    path, start = STARTS[name]
    if name == "runs.stream_text":
        responses.add(
            responses.POST,
            BASE + path,
            body='data: {"type": "done"}\n\n',
            content_type="text/event-stream",
        )
    else:
        responses.add(responses.POST, BASE + path, json=DONE)
    responses.add(responses.GET, f"{BASE}/runs/42", json=DONE)
    start(max_cost_usd=2.5)
    assert json.loads(responses.calls[0].request.body)["max_cost_usd"] == 2.5


@responses.activate
def test_no_limit_sends_no_key():
    responses.add(responses.POST, f"{BASE}/runs/", json=DONE)
    Runs(_http()).create(message="hi", stream=False)
    assert "max_cost_usd" not in json.loads(responses.calls[0].request.body)

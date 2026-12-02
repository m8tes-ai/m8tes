"""A reply can switch the run's model and reasoning effort from that reply on."""

import json

import responses

from m8tes._http import HTTPClient
from m8tes._resources.runs import Runs

BASE = "https://api.m8tes.ai/v2"


def _run_json(**extra):
    return {"id": 42, "status": "running", "teammate_id": 1, **extra}


def _sent_body() -> dict:
    return json.loads(responses.calls[0].request.body)


@responses.activate
def test_reply_sends_the_model_and_effort_it_was_given():
    responses.add(responses.POST, f"{BASE}/runs/42/reply", json=_run_json(), status=200)
    Runs(HTTPClient(api_key="m8_test123", base_url=BASE, timeout=10)).reply(
        42, message="More", stream=False, model="gpt-6.2-astra", effort="low"
    )
    body = _sent_body()
    assert body["model"] == "gpt-6.2-astra"
    assert body["effort"] == "low"


@responses.activate
def test_reply_without_a_switch_sends_neither_key():
    responses.add(responses.POST, f"{BASE}/runs/42/reply", json=_run_json(), status=200)
    Runs(HTTPClient(api_key="m8_test123", base_url=BASE, timeout=10)).reply(
        42, message="More", stream=False
    )
    body = _sent_body()
    assert "model" not in body
    assert "effort" not in body


def test_run_reads_the_prompt_cache_window():
    from m8tes._types import Run

    assert Run.from_dict(_run_json(prompt_cache_ttl_seconds=3600)).prompt_cache_ttl_seconds == 3600
    assert Run.from_dict(_run_json()).prompt_cache_ttl_seconds is None

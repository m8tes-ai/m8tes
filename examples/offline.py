"""
Run the real m8tes client with no account, no network and no spend.

`MockM8tes` answers the client's own HTTP calls with a canned reply, so the request building,
streaming and error handling you test are the ones you ship. It does not run an agent.

Usage:
    pip install m8tes
    python offline.py
"""

from m8tes.testing import MockM8tes, StreamBuilder

client = MockM8tes()
client.mock.add(
    "POST",
    "/runs/",
    stream=StreamBuilder().metadata(run_id=1).text("Hi Sam, I am sorry to see you go.").done(),
)

for text in client.runs.stream_text(
    message="Draft a warm reply to a customer asking to cancel.",
    user_id="hello_world",
    raise_on_error=True,
):
    print(text)

# The request the client built, so you can check what a real run would send.
print(client.mock.calls[0].json)

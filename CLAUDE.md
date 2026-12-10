# CLAUDE.md

The Python SDK and the `m8tes` CLI for [m8tes.ai](https://m8tes.ai). The SDK wraps auth,
SSE streaming and typed payloads for the V2 API. This directory is published to the public
`m8tes-ai/m8tes` repo, so keep everything here fit to publish. Usage: `README.md`.

## Layout

```
m8tes/
├── _client.py      # M8tes entry point; attaches one resource object per V2 resource
├── _http.py        # auth, retries (429/5xx), structured error parsing
├── _resources/     # one module per resource (teammates.py exports Agents; client.teammates is an alias)
├── _types.py       # dataclasses for API objects; ListResponse
├── _exceptions.py  # M8tesError → NotFoundError, AuthenticationError, …
├── _streaming.py   # RunStream context manager over the SSE parser
├── streaming.py    # SSE parsing (StreamEvent types, AISDKStreamParser)
├── cli/            # `m8tes` entry point (main.py) and commands/
├── auth/           # CLI session auth: credential store, login flows, JWT transport (http.py)
└── exceptions.py   # CLI/session errors (V2 errors live in _exceptions.py)
```

## Rules

- **The CLI is a V2 API customer.** It uses the same `_client.py` a developer does. The only
  exception is session auth (register, login, logout, token refresh, Google OAuth link) in
  `m8tes/auth/`, which uses browser/JWT `/api/v1` routes. Never add a product call to that
  transport: a resource the CLI needs and the SDK lacks is a V2 gap to fix.
- Keep CLI commands thin: delegate to `_resources/` methods.
- List methods return `ListResponse` (`.data`, `.has_more`, `.auto_paging_iter()`).
- `user_id` maps to `end_user_id` for multi-tenancy.
- Create and update methods take keyword args matching the V2 schema. A backend payload change
  updates `_types.py` too.
- HTTP errors become typed exceptions with `.status_code`, `.message` and `.request_id`.
- Chat and task are the same flow (both create a Task and a Run). New commands and methods must
  work for both.

## Testing

```bash
make install            # via uv
make check              # format, lint, type-check, tests with coverage
make test-integration   # needs the backend at localhost:8000
m8tes --dev auth login  # CLI against the local API
```

- Unit tests mock HTTP and SSE.
- Every new V2 resource or method needs integration tests in
  `tests/integration/test_v2_integration.py`: try/finally cleanup, `_uid()` for unique user ids,
  success and error paths.

## After every SDK change

1. Add a fragment at `changelog.d/<slug>.<category>.md` saying what changed and why. Never edit
   `## [Unreleased]` in `CHANGELOG.md`. See `changelog.d/README.md`.
2. Do not bump `pyproject.toml` in a product PR. The version and the dated changelog section land
   together in the release.

## Release Checklist

- Bump the version in `pyproject.toml`.
- From the repo root, fold `changelog.d/` into that version:
  `python scripts/assemble_changelog.py --version X.Y.Z --changelog sdk/py/CHANGELOG.md --fragment-dir sdk/py/changelog.d --date YYYY-MM-DD`
- `make check` clean and the integration suite green.
- `m8tes --help` shows any new commands or flags.

API docs: [m8tes.ai/docs](https://m8tes.ai/docs).

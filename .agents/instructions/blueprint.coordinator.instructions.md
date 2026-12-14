---
name: "Coordinator and API Client"
description: "Where the coordinator, the API client and its exception hierarchy live in this layout, and the library decision"
applyTo: "custom_components/**/coordinator/**/*.py, custom_components/**/api/**/*.py"
paths:
  - "custom_components/**/coordinator/**/*.py"
  - "custom_components/**/api/**/*.py"
---

# Coordinator and API Client Instructions

**Procedure:** `haci-coordinator-debug` (plugin `haci-build`) — load it when data is stale, entities are unavailable or
setup fails. The Home Assistant rules for the coordinator and the API client are `haci.coordinator`, which loads with
this file; what follows is only what this project adds. Running and reading the development instance is
[`blueprint-dev-instance`](../skills/blueprint-dev-instance/SKILL.md).

- **Applies to** `custom_components/<domain>/coordinator/` and `custom_components/<domain>/api/`. An integration that
  fetches nothing has no `api/` package; the layering is unchanged.
- Entities in the `<platform>/` packages read `coordinator.data`; only `coordinator/` calls `api/`.
- `api/` imports nothing from `homeassistant` or the rest of the integration; `script/architecture-check` rejects it.
  What needs `hass` is the coordinator's job, and it hands the client the result: a URL from `get_url()`, a webhook
  ID. This overrides `haci.coordinator` where it places those helpers in the client.
- An integration that computes from other entities or the clock fetches nothing: `update_interval=None`,
  `_async_update_data` computes the first value for `async_config_entry_first_refresh()`, and a state or time listener
  registered with `entry.async_on_unload()` recomputes and hands the result over with `async_set_updated_data()`. A
  polling interval would recompute whether or not an input changed.
- The `aiohttp` session comes from `async_get_clientsession(hass)` in `__init__.py`, which also calls
  `async_config_entry_first_refresh()` in `async_setup_entry()`.
- The exception hierarchy is defined in `api/__init__.py`: `{ClassPrefix}ApiClientError`,
  `{ClassPrefix}ApiClientCommunicationError`, `{ClassPrefix}ApiClientAuthenticationError` and
  `{ClassPrefix}ApiClientRateLimitError(retry_after)`.
- A debug line that masks a key, token or account ID follows `partial_redact` in
  [`blueprint.python`](blueprint.python.instructions.md#error-handling); in `api/`, which cannot import it, a small
  helper of the client's own does the same.

## API client or PyPI library

The criteria are in `AGENTS.md` § Custom Integration Flexibility. The choice is expensive to reverse: record it in a
decision record in `docs/development/decisions/` (see [`blueprint-decisions`](../skills/blueprint-decisions/SKILL.md)).
Adding the dependency itself — `manifest.json` **and** `requirements.txt`, kept in sync — is covered by
[`blueprint-tooling`](../skills/blueprint-tooling/SKILL.md).

## Package organization

Split large modules (~200–400 lines per file):

- `coordinator/base.py` — core coordinator
- `coordinator/data_processing.py` — transform helpers
- `api/client.py` — main client
- `api/auth.py` — auth helpers (OAuth, token refresh)
- `api/endpoints/` — grouped endpoints (if many)
- `coordinator/sources/` — one adapter per source, once there are two or more (below)

Computation that needs no Home Assistant goes to `logic/`, not into a coordinator module
([`blueprint.logic`](blueprint.logic.instructions.md)).

## Several sources

When the integration reads the same kind of data from two or more interchangeable sources:

- Each raw client stays in `api/<source>/`, under the rules above, with its own exceptions deriving from the shared
  hierarchy.
- One adapter per source in `coordinator/sources/<source>.py` translates that source into the `logic/` model and
  meets the `Protocol` in `coordinator/sources/base.py`. The adapter maps the client's exceptions; the coordinator
  turns them into `UpdateFailed` or `ConfigEntryAuthFailed` as it does for one source.
- A config entry uses exactly one source. The coordinator calls only the protocol, never a client, and picks the
  adapter from the entry through a mapping in `coordinator/sources/__init__.py`; adding a source touches that mapping
  and nothing in the coordinator. Falling back to another source is not part of this shape.
- A source that is another integration — its action, its entities — is an adapter with no client: adapters may use
  `hass`, clients may not.

---
name: "Data Model and Computation"
description: "What belongs in logic/, and what it may not import"
applyTo: "custom_components/**/logic/**/*.py"
paths:
  - "custom_components/**/logic/**/*.py"
---

# Logic Instructions

`custom_components/<domain>/logic/` holds the data model the coordinator hands to the entities and every computation
on it: periods, ratings, schedules, statistics. It exists only when the integration computes something; one that shows
what it fetched has none.

- **No `homeassistant` import, no I/O.** No `hass`, no session, no file, no clock read: the current time is a
  parameter. `script/architecture-check` rejects an import of Home Assistant or the rest of the integration.
- Callers are `coordinator/` and `service_actions/`. Entities read the result through `coordinator.data`, never by
  calling into `logic/`.
- With several sources, the model here is what every adapter in `coordinator/sources/` translates into
  ([`blueprint.coordinator`](blueprint.coordinator.instructions.md#several-sources)). A field only one source has is
  optional, not a reason for a source-specific model.
- Classes need no class prefix here, and the modules import only each other, the standard library and declared
  requirements, so the package can later move into a library unchanged.
- Tests call the functions directly, without the `hass` fixture; a test that needs Home Assistant is testing the
  coordinator.

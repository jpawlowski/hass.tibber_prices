---
id: 20261206-no-reconfigure-flow
status: rejected
---

# No reconfigure flow on a home's entry

## Context

The Quality Scale rule `reconfiguration-flow` asks for a way to change an entry's setup without removing it. The
import audit (#287) listed the missing flow. A home's `entry.data` holds the access token, the home ID and the home
details read at setup; everything a user tunes lives in the options flow.

## Decision

Do not add a reconfigure flow. The token is the only thing in `entry.data` a user could want to change, and the reauth
flow already replaces it, including checking that the new token reaches the home. The home ID is the entry's identity:
another home is another entry, with its own device and entities, so switching it in place would rewrite the entity
history of one home with the prices of another.

## Consequences

To use a new token while the old one still works, the user waits for reauth or removes and re-adds the home. The rule
`reconfiguration-flow` is answered as exempt with this reasoning when the Quality Scale is reviewed.

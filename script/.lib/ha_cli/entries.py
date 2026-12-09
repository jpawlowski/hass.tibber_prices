"""Changing config entries and subentries: delete, disable, enable.

Every command here changes only entries of the domain in scope, even when an entry
id is given. Deleting additionally needs `--real-instance` unless the target is
this checkout's own development instance, so a leftover HA_URL cannot cost
anyone their configuration.
"""

import os
from typing import TYPE_CHECKING, Any

from .client import HaError
from .commands import ENTRY, report_change, resolve_entry
from .instance import CONFIG_DIR
from .output import emit_json, emit_table

if TYPE_CHECKING:
    import argparse

    from .client import HaClient


async def resolve_own_entry(client: HaClient, domain: str, entry_id: str | None) -> dict[str, Any]:
    """Return one config entry of the domain in scope, refusing another integration's."""
    entry = await resolve_entry(client, domain, entry_id)
    if entry["domain"] != domain:
        raise HaError(
            f"{entry['entry_id']} belongs to {entry['domain']}, not {domain} — "
            f"run `script/ha --domain {entry['domain']} …` to change it"
        )
    return entry


async def require_deletable(client: HaClient, args: argparse.Namespace, what: str) -> None:
    """Stop a deletion on any instance but this checkout's, unless --real-instance was passed.

    Both have to hold. Two dev containers report the same config directory, and the
    environment slots of one checkout accept the same copied token.
    Call it after a request the instance answered, so that the token was accepted.
    """
    if args.real_instance:
        return
    if client.uses_dev_token:
        config_dir = (await client.rest("GET", "/api/config")).get("config_dir")
        if config_dir and os.path.realpath(config_dir) == os.path.realpath(CONFIG_DIR):
            return
    raise HaError(
        f"not deleting {what}: {client.url} is not known to be this checkout's development instance "
        "— pass --real-instance if you mean to delete it there"
    )


async def list_subentries(client: HaClient, entry_id: str) -> list[dict[str, Any]]:
    """Return the subentries of one config entry."""
    return await client.ws("config_entries/subentries/list", entry_id=entry_id)


async def resolve_subentry(client: HaClient, entry: dict[str, Any], subentry_id: str) -> dict[str, Any]:
    """Return one subentry of a config entry."""
    for subentry in await list_subentries(client, entry["entry_id"]):
        if subentry["subentry_id"] == subentry_id:
            return subentry
    raise HaError(f"{entry['title']} has no subentry with id {subentry_id}")


async def cmd_delete(client: HaClient, args: argparse.Namespace) -> int:
    """Delete a config entry with its devices and entities."""
    entry = await resolve_own_entry(client, args.domain, args.entry_id)
    label = f"{entry['title']} ({entry['entry_id']})"
    await require_deletable(client, args, label)
    result = await client.rest("DELETE", f"{ENTRY}/{entry['entry_id']}")
    return report_change(args, result, f"deleted {label}")


async def _set_disabled(client: HaClient, args: argparse.Namespace, disabled_by: str | None, verb: str) -> int:
    entry = await resolve_own_entry(client, args.domain, args.entry_id)
    result = await client.ws("config_entries/disable", entry_id=entry["entry_id"], disabled_by=disabled_by)
    return report_change(args, result, f"{verb} {entry['title']} ({entry['entry_id']})")


async def cmd_disable(client: HaClient, args: argparse.Namespace) -> int:
    """Disable a config entry, which unloads it and keeps its configuration."""
    return await _set_disabled(client, args, "user", "disabled")


async def cmd_enable(client: HaClient, args: argparse.Namespace) -> int:
    """Enable a disabled config entry and set it up again."""
    return await _set_disabled(client, args, None, "enabled")


async def cmd_subentries_list(client: HaClient, args: argparse.Namespace) -> int:
    """List the subentries of a config entry."""
    entry = await resolve_entry(client, args.domain, args.entry_id)
    subentries = await list_subentries(client, entry["entry_id"])
    if args.json:
        emit_json(subentries)
        return 0
    emit_table(
        subentries,
        ["subentry_id", "subentry_type", "title", "unique_id"],
        empty=f"{entry['title']} has no subentries",
    )
    return 0


async def cmd_subentries_delete(client: HaClient, args: argparse.Namespace) -> int:
    """Delete one subentry with its devices and entities."""
    entry = await resolve_own_entry(client, args.domain, args.entry)
    subentry = await resolve_subentry(client, entry, args.subentry_id)
    label = f"subentry {subentry['title']} ({subentry['subentry_id']})"
    await require_deletable(client, args, label)
    await client.ws("config_entries/subentries/delete", entry_id=entry["entry_id"], subentry_id=subentry["subentry_id"])
    return report_change(args, {"deleted": args.subentry_id}, f"deleted {label}")

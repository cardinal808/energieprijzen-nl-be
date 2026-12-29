"""Serve the table to an older core (stable channel, since 0.21.0).

The site publishes two channels: ``/v2/`` for the latest stable release of
the consumer (its core version is in ``data/consumers.json``) and
``/v2/next/`` with everything. ``downgrade`` turns the full table into one
an older core can read, using ``x-downgrade`` in the schema:

- ``drop``: leave the field out; the older core computes as it did before
  the field existed.
- ``nullify``: the tariff value becomes null and loses its newer keys; the
  user fills it in (e.g. an indication from comparison sites for a core
  that does not know indications).

A field newer than the target core without ``x-downgrade`` stops the
downgrade (``CannotDowngrade``): it then only goes to ``/v2/next/``.
"""

from __future__ import annotations

import copy
from typing import Any

from .tariff_table import _version


class CannotDowngrade(ValueError):
    """The table uses a field that has no safe form for the target core."""


def newer_fields(schema: dict[str, Any], target: str) -> dict[str, tuple[str, str | None]]:
    """name -> (x-since, x-downgrade) for every schema field newer than ``target``."""
    out: dict[str, tuple[str, str | None]] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in (node.get("properties") or {}).items():
                if isinstance(v, dict) and "x-since" in v and _version(v["x-since"]) > _version(target):
                    out[k] = (v["x-since"], v.get("x-downgrade"))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(schema)
    out.pop("min_core", None)
    return out


def downgrade(table: dict[str, Any], schema: dict[str, Any], target: str) -> tuple[dict[str, Any], list[str]]:
    """The table for core ``target`` and a list of what changed (for meta/logs)."""
    fields = newer_fields(schema, target)
    changes: list[str] = []
    out = copy.deepcopy(table)

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            nullify = [k for k in node if k in fields and fields[k][1] == "nullify" and node[k]]
            if nullify and "value" in node:
                node["value"] = None
                changes.append(f"{path}: value null ({', '.join(nullify)})")
            for k in list(node):
                if k not in fields:
                    continue
                since, how = fields[k]
                if how in ("drop", "nullify"):
                    del node[k]
                    if how == "drop":
                        changes.append(f"{path}.{k}: dropped (since {since})")
                else:
                    raise CannotDowngrade(f"{path}.{k} needs core {since} and has no x-downgrade")
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(out, "")
    if "min_core" in out and _version(out["min_core"]) > _version(target):
        out["min_core"] = target
    return out, changes

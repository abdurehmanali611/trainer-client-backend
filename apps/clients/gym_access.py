"""Read-only "Gym access" data for a client (gym-platform spec 7.2, 9).

The trainer system owns this data: it requests the client's door machine ID
from the gym backend over the signed link API and stores the result on the
client row (``fitness_client``). This backend only reads it.

Columns this module expects on ``fitness_client`` (written by the trainer
system, all optional):

    gym_name         varchar  - name of the gym the trainer's client trains at
    gym_machine_id   integer  - door machine ID allocated by the gym backend
    gym_sync_status  varchar  - ``pending`` | ``synced``

``Client`` is an unmanaged model, so adding the columns to it would break every
query until the trainer migration lands. Instead they are read with a raw
query, only if they exist, so this backend works before and after the trainer
side ships. Nothing here touches payment, apex-block or door-allow logic.
"""
from __future__ import annotations

from django.db import connection

TABLE = "fitness_client"
COLUMNS = ("gym_name", "gym_machine_id", "gym_sync_status")

_columns_present: frozenset[str] | None = None


def _present_columns() -> frozenset[str]:
    global _columns_present
    if _columns_present is None:
        with connection.cursor() as cur:
            described = connection.introspection.get_table_description(cur, TABLE)
        names = {col.name for col in described}
        found = frozenset(c for c in COLUMNS if c in names)
        # Only cache a positive answer so the card appears once the trainer
        # side migrates, without a restart.
        if found:
            _columns_present = found
        return found
    return _columns_present


def gym_access_payload(client_id: int) -> dict | None:
    """``{gym_name, machine_id, sync_status}`` or ``None`` when not linked."""
    cols = _present_columns()
    if not cols:
        return None
    selected = [c for c in COLUMNS if c in cols]
    q = connection.ops.quote_name
    sql = "SELECT {} FROM {} WHERE id = %s".format(
        ", ".join(q(c) for c in selected), q(TABLE)
    )
    with connection.cursor() as cur:
        cur.execute(sql, [client_id])
        row = cur.fetchone()
    if row is None:
        return None
    data = dict(zip(selected, row))
    gym_name = (data.get("gym_name") or "").strip()
    machine_id = data.get("gym_machine_id")
    if not gym_name and machine_id is None:
        return None
    status = data.get("gym_sync_status")
    if status not in ("pending", "synced"):
        status = "synced" if machine_id is not None else "pending"
    return {"gym_name": gym_name, "machine_id": machine_id, "sync_status": status}

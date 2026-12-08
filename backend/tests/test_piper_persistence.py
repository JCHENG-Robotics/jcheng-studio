"""Additive operation-store migration and restart recovery."""

from __future__ import annotations

import sqlite3

from app.adapters.mock import MockRobotAdapter
from app.persistence.store import EventStore
from app.service import RobotService


def test_old_database_gains_the_operation_tables_without_losing_data(
    settings, clock
) -> None:
    store = EventStore(settings.db_path)
    with store._conn:  # noqa: SLF001 - simulate a pre-operation database
        store._conn.execute(  # noqa: SLF001
            """
            INSERT INTO commands(command_id, session_id, status, targets_json,
                                 created_at, updated_at, error_code,
                                 details_json, stage_history_json, schema_version)
            VALUES ('cmd-old', 's-old', 'Completed', '[]',
                    '2026-11-30T00:00:00Z', '2026-11-30T00:00:01Z', NULL,
                    '{}', '[]', 1)
            """
        )
        store._conn.execute("DROP TABLE piper_operations")  # noqa: SLF001
        store._conn.execute(  # noqa: SLF001
            "DELETE FROM schema_migrations WHERE version = 2"
        )
    store.close()

    reopened = EventStore(settings.db_path)
    try:
        command = reopened.get_command("cmd-old")
        assert command is not None and command["status"] == "Completed"
        assert reopened.list_piper_operations() == []
        versions = {
            row[0]
            for row in reopened._conn.execute(  # noqa: SLF001
                "SELECT version FROM schema_migrations"
            )
        }
        assert {1, 2}.issubset(versions)
    finally:
        reopened.close()


def test_restart_turns_submitting_into_outcome_unknown(
    settings, mapping, clock
) -> None:
    store = EventStore(settings.db_path)
    assert store.insert_piper_operation(
        operation_id="op-interrupted",
        device_id="agilex.piper-x",
        trajectory_id="smoke",
        points_sha256="sha256:points",
        contract_hash="sha256:contract",
        profile_hash="sha256:profile",
        intent_id="intent-1",
        idempotency_key="idem-1",
        preview_token_hash="sha256:preview",
        lease_id="lease-1",
        holder="tester",
        lease_auto=True,
        state="SUBMITTING",
        created_at="2026-12-08T00:00:00Z",
    )
    service = RobotService(
        settings,
        mapping,
        MockRobotAdapter(mapping, clock=clock),
        store,
        clock=clock,
    )
    try:
        operation = service.store.get_piper_operation("op-interrupted")
        assert operation is not None
        assert operation["state"] == "OUTCOME_UNKNOWN"
        assert operation["reason_code"] == "STUDIO_RESTART"
        listed = service.piper_replay_operations()["items"]
        assert listed and listed[0]["unresolved"] is True
    finally:
        service.close()


def test_migration_is_idempotent_on_reopen(settings) -> None:
    first = EventStore(settings.db_path)
    first.close()
    second = EventStore(settings.db_path)
    try:
        rows = second._conn.execute(  # noqa: SLF001
            "SELECT version, COUNT(*) FROM schema_migrations GROUP BY version"
        ).fetchall()
        assert all(count == 1 for _, count in rows)
    finally:
        second.close()
    # sqlite3 import is kept for the type check above on some platforms.
    assert sqlite3.sqlite_version

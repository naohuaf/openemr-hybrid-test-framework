"""Direct MySQL/MariaDB client for DB consistency assertions and test cleanup."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterator

import pymysql

from config.settings import Settings, get_settings


@dataclass(frozen=True)
class BillingSummary:
    pid: int
    encounter: int
    charge_total: Decimal
    paid_total: Decimal
    balance: Decimal
    billing_rows: list[dict[str, Any]]
    payment_rows: list[dict[str, Any]]


class MySQLClient:
    """Thin pymysql wrapper focused on read verification and idempotent teardown."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    @contextmanager
    def _connection(self) -> Iterator[pymysql.Connection]:
        conn = pymysql.connect(
            host=self.settings.db_host,
            port=self.settings.db_port,
            user=self.settings.db_user,
            password=self.settings.db_password,
            database=self.settings.db_name,
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=5,
            cursorclass=pymysql.cursors.DictCursor,
        )
        try:
            yield conn
        finally:
            conn.close()

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return list(cur.fetchall())

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._connection() as conn:
            with conn.cursor() as cur:
                return cur.execute(sql, params)

    def get_patient_by_pid(self, pid: int) -> dict[str, Any] | None:
        return self.fetch_one(
            "SELECT pid, fname, lname, DOB, sex, city, phone_cell "
            "FROM patient_data WHERE pid = %s",
            (pid,),
        )

    def get_patients_by_last_name(self, last_name: str) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT pid, fname, lname, DOB, sex FROM patient_data WHERE lname = %s",
            (last_name,),
        )

    def get_encounters_by_pid(self, pid: int) -> list[dict[str, Any]]:
        return self.fetch_all(
            "SELECT id, pid, encounter, date, reason, facility_id, billing_facility, pc_catid "
            "FROM form_encounter WHERE pid = %s ORDER BY id ASC",
            (pid,),
        )

    def get_encounter(self, pid: int, encounter: int) -> dict[str, Any] | None:
        return self.fetch_one(
            "SELECT id, pid, encounter, date, reason, facility_id, billing_facility, pc_catid "
            "FROM form_encounter WHERE pid = %s AND encounter = %s",
            (pid, encounter),
        )

    def get_billing_summary(self, pid: int, encounter: int) -> BillingSummary:
        billing_rows = self.fetch_all(
            "SELECT id, code_type, code, fee, units, activity "
            "FROM billing WHERE pid = %s AND encounter = %s AND activity = 1 "
            "ORDER BY id ASC",
            (pid, encounter),
        )
        payment_rows = self.fetch_all(
            "SELECT sequence_no, session_id, pay_amount, adj_amount, memo, account_code "
            "FROM ar_activity WHERE pid = %s AND encounter = %s AND deleted IS NULL "
            "ORDER BY sequence_no ASC",
            (pid, encounter),
        )
        charge_total = sum(
            (Decimal(str(row["fee"] or "0.00")) for row in billing_rows),
            Decimal("0.00"),
        )
        paid_total = sum(
            (
                Decimal(str(row["pay_amount"] or "0.00"))
                + Decimal(str(row["adj_amount"] or "0.00"))
                for row in payment_rows
            ),
            Decimal("0.00"),
        )
        return BillingSummary(
            pid=pid,
            encounter=encounter,
            charge_total=charge_total.quantize(Decimal("0.01")),
            paid_total=paid_total.quantize(Decimal("0.01")),
            balance=(charge_total - paid_total).quantize(Decimal("0.01")),
            billing_rows=billing_rows,
            payment_rows=payment_rows,
        )

    def cleanup_patient(self, pid: int) -> None:
        """Delete all test-generated rows linked to a patient PID idempotently."""
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT session_id FROM ar_activity WHERE pid = %s AND session_id > 0",
                    (pid,),
                )
                session_ids = [row["session_id"] for row in cur.fetchall()]
                cur.execute("DELETE FROM ar_activity WHERE pid = %s", (pid,))
                for sid in session_ids:
                    cur.execute("DELETE FROM ar_session WHERE session_id = %s", (sid,))
                cur.execute("DELETE FROM billing WHERE pid = %s", (pid,))
                cur.execute("DELETE FROM forms WHERE pid = %s", (pid,))
                cur.execute("DELETE FROM form_encounter WHERE pid = %s", (pid,))
                cur.execute("DELETE FROM patient_data WHERE pid = %s", (pid,))

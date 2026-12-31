"""Transactional review and local CRM handoff for a public agency record."""

import re

import psycopg
from psycopg.rows import dict_row

BOOKING_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
AGENCY_CODE = re.compile(r"[0-9]{3,4}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    booking_id text PRIMARY KEY,
    agency_code text NOT NULL,
    agency_name text NOT NULL,
    abbreviation text NOT NULL,
    source_sha256 text NOT NULL,
    decision text CHECK (decision IN ('approve', 'hold'))
);
CREATE TABLE IF NOT EXISTS handoff_outbox (
    booking_id text PRIMARY KEY REFERENCES cases (booking_id)
);
CREATE TABLE IF NOT EXISTS crm_receipts (
    booking_id text PRIMARY KEY REFERENCES handoff_outbox (booking_id),
    agency_code text NOT NULL,
    agency_name text NOT NULL,
    source_sha256 text NOT NULL
);
"""


class WorkflowError(Exception):
    """A workflow failure with a stable HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Store:
    def __init__(self, dsn: str, registry: dict[str, dict[str, str]], source_sha256: str):
        self._dsn = dsn
        self._registry = {code: dict(agency) for code, agency in registry.items()}
        self._source_sha256 = source_sha256

    def _connect(self):
        return psycopg.connect(self._dsn, connect_timeout=5, row_factory=dict_row)

    def initialize(self):
        with self._connect() as db:
            db.execute(SCHEMA)

    @staticmethod
    def _booking_id(value):
        if not isinstance(value, str) or not BOOKING_ID.fullmatch(value):
            raise WorkflowError(400, "invalid booking_id")

    @staticmethod
    def _locked_case(db, booking_id):
        # Every write locks the case before reading the outbox or CRM receipt.
        case = db.execute(
            "SELECT * FROM cases WHERE booking_id = %s FOR UPDATE", (booking_id,)
        ).fetchone()
        if case is None:
            raise WorkflowError(404, "booking not found")
        return case

    @staticmethod
    def _report(db, booking_id):
        row = db.execute(
            """
            SELECT c.booking_id, c.agency_code, c.agency_name, c.abbreviation,
                   c.source_sha256, c.decision, o.booking_id IS NOT NULL AS queued,
                   r.booking_id IS NOT NULL AS delivered,
                   CASE WHEN r.booking_id IS NOT NULL THEN to_jsonb(r) END AS receipt
            FROM cases AS c
            LEFT JOIN handoff_outbox AS o USING (booking_id)
            LEFT JOIN crm_receipts AS r ON r.booking_id = c.booking_id
            WHERE c.booking_id = %s
            """,
            (booking_id,),
        ).fetchone()
        if row is None:
            raise WorkflowError(404, "booking not found")
        return row

    def _check_evidence(self, case):
        agency = self._registry.get(case["agency_code"])
        if (
            case["source_sha256"] != self._source_sha256
            or agency is None
            or case["agency_name"] != agency["agency_name"]
            or case["abbreviation"] != agency["abbreviation"]
        ):
            raise WorkflowError(409, "pinned agency evidence does not match the registry")

    def create(self, booking_id, agency_code):
        self._booking_id(booking_id)
        if not isinstance(agency_code, str) or not AGENCY_CODE.fullmatch(agency_code):
            raise WorkflowError(400, "invalid agency_code")
        agency = self._registry.get(agency_code)
        if agency is None:
            raise WorkflowError(404, "agency not found")

        with self._connect() as db:
            db.execute(
                """
                INSERT INTO cases (booking_id, agency_code, agency_name, abbreviation, source_sha256)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (booking_id) DO NOTHING
                """,
                (
                    booking_id,
                    agency_code,
                    agency["agency_name"],
                    agency["abbreviation"],
                    self._source_sha256,
                ),
            )
            case = self._locked_case(db, booking_id)
            if case["agency_code"] != agency_code:
                raise WorkflowError(409, "booking_id is already bound to a different agency")
            self._check_evidence(case)
            return self._report(db, booking_id)

    def review(self, booking_id, decision):
        self._booking_id(booking_id)
        if decision not in ("approve", "hold"):
            raise WorkflowError(400, "decision must be approve or hold")
        with self._connect() as db:
            case = self._locked_case(db, booking_id)
            current = self._report(db, booking_id)
            if current["delivered"]:
                if decision != case["decision"]:
                    raise WorkflowError(409, "delivered booking decision cannot change")
                return current
            # A local hold can stop a pending handoff even if the registry changed.
            if decision == "approve":
                self._check_evidence(case)
            if decision != case["decision"]:
                db.execute(
                    "UPDATE cases SET decision = %s WHERE booking_id = %s",
                    (decision, booking_id),
                )
            return self._report(db, booking_id)

    def enqueue(self, booking_id):
        self._booking_id(booking_id)
        with self._connect() as db:
            case = self._locked_case(db, booking_id)
            current = self._report(db, booking_id)
            if current["delivered"]:
                return current
            if case["decision"] != "approve":
                raise WorkflowError(409, "booking must be approved to queue")
            self._check_evidence(case)
            db.execute(
                """
                INSERT INTO handoff_outbox (booking_id) VALUES (%s)
                ON CONFLICT (booking_id) DO NOTHING
                """,
                (booking_id,),
            )
            return self._report(db, booking_id)

    def deliver(self, booking_id):
        self._booking_id(booking_id)
        with self._connect() as db:
            case = self._locked_case(db, booking_id)
            current = self._report(db, booking_id)
            if current["delivered"]:
                return current
            if case["decision"] != "approve" or not current["queued"]:
                raise WorkflowError(409, "booking must be queued and currently approved")
            self._check_evidence(case)
            db.execute(
                """
                INSERT INTO crm_receipts (booking_id, agency_code, agency_name, source_sha256)
                VALUES (%s, %s, %s, %s)
                """,
                (booking_id, case["agency_code"], case["agency_name"], case["source_sha256"]),
            )
            return self._report(db, booking_id)

    def inspect(self, booking_id):
        self._booking_id(booking_id)
        with self._connect() as db:
            return self._report(db, booking_id)

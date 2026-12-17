"""SQLite persistence for the mock ERP. Deliberately knows nothing about idempotency:
like many legacy systems it will happily store the same application twice."""

import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    erp_number TEXT UNIQUE,
    external_ref TEXT,
    name_en TEXT NOT NULL,
    name_ar TEXT,
    legal_form TEXT NOT NULL,
    activity_codes TEXT NOT NULL,
    capital TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending',
    remarks TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shareholders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    registration_id INTEGER NOT NULL REFERENCES registrations(id),
    full_name TEXT NOT NULL,
    nationality TEXT NOT NULL,
    passport_no TEXT NOT NULL,
    date_of_birth TEXT NOT NULL,
    share_pct TEXT NOT NULL
);
"""


@dataclass
class Shareholder:
    id: int
    full_name: str
    nationality: str
    passport_no: str
    date_of_birth: str  # ISO
    share_pct: str


@dataclass
class Registration:
    id: int
    erp_number: str
    external_ref: str | None
    name_en: str
    name_ar: str | None
    legal_form: str
    activity_codes: list[str]
    capital: str
    status: str
    remarks: str
    created_at: str
    updated_at: str
    shareholders: list[Shareholder] = field(default_factory=list)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._db.executescript("DELETE FROM shareholders; DELETE FROM registrations;")

    def create(self, data: dict[str, str]) -> Registration:
        now = _now()
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO registrations (external_ref, name_en, name_ar, legal_form, activity_codes,"
                " capital, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    data.get("external_ref") or None,
                    data["name_en"],
                    data.get("name_ar") or None,
                    data["legal_form"],
                    data["activity_codes"],
                    data["capital"],
                    now,
                    now,
                ),
            )
            reg_id = cur.lastrowid
            assert reg_id is not None
            erp_number = f"REG-{datetime.now(UTC).year}-{reg_id:06d}"
            self._db.execute(
                "UPDATE registrations SET erp_number = ? WHERE id = ?", (erp_number, reg_id)
            )
        reg = self.get(reg_id)
        assert reg is not None
        return reg

    def import_legacy(
        self, data: dict[str, str], status: str, remarks: str, at: str, shareholders: list[dict]
    ) -> Registration:
        """Back-fill a historical record (demo data): created, finalised and stamped at `at`."""
        reg = self.create(data)
        with self._lock:
            self._db.execute(
                "UPDATE registrations SET status = ?, remarks = ?, created_at = ?, updated_at = ?"
                " WHERE id = ?",
                (status, remarks, at, at, reg.id),
            )
        for sh in shareholders:
            self.add_shareholder(reg.id, sh)
        imported = self.get(reg.id)
        assert imported is not None
        return imported

    def update(self, reg_id: int, data: dict[str, str]) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE registrations SET external_ref = ?, name_en = ?, name_ar = ?, legal_form = ?,"
                " activity_codes = ?, capital = ?, updated_at = ? WHERE id = ?",
                (
                    data.get("external_ref") or None,
                    data["name_en"],
                    data.get("name_ar") or None,
                    data["legal_form"],
                    data["activity_codes"],
                    data["capital"],
                    _now(),
                    reg_id,
                ),
            )

    def set_status(self, reg_id: int, status: str, remarks: str) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE registrations SET status = ?, remarks = ?, updated_at = ? WHERE id = ?",
                (status, remarks, _now(), reg_id),
            )

    def add_shareholder(self, reg_id: int, data: dict[str, str]) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO shareholders (registration_id, full_name, nationality, passport_no,"
                " date_of_birth, share_pct) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    reg_id,
                    data["full_name"],
                    data["nationality"],
                    data["passport_no"],
                    data["date_of_birth"],
                    data["share_pct"],
                ),
            )

    def get(self, reg_id: int) -> Registration | None:
        row = self._db.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone()
        if row is None:
            return None
        shareholders = [
            Shareholder(**{k: r[k] for k in Shareholder.__dataclass_fields__})
            for r in self._db.execute(
                "SELECT * FROM shareholders WHERE registration_id = ? ORDER BY id", (reg_id,)
            )
        ]
        return Registration(
            **{
                k: row[k]
                for k in Registration.__dataclass_fields__
                if k not in {"activity_codes", "shareholders"}
            },
            activity_codes=[c for c in row["activity_codes"].split(",") if c],
            shareholders=shareholders,
        )

    def search(self, external_ref: str = "", name: str = "") -> list[Registration]:
        sql = "SELECT id FROM registrations WHERE 1 = 1"
        args: list[str] = []
        if external_ref:
            sql += " AND external_ref = ?"
            args.append(external_ref.strip())
        if name:
            sql += " AND name_en LIKE ?"
            args.append(f"%{name.strip()}%")
        sql += " ORDER BY id DESC LIMIT 50"
        return [r for (reg_id,) in self._db.execute(sql, args) if (r := self.get(reg_id))]

    def all(self) -> list[Registration]:
        return [
            r
            for (reg_id,) in self._db.execute("SELECT id FROM registrations ORDER BY id")
            if (r := self.get(reg_id))
        ]

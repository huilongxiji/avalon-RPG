"""Durable simulation jobs; no ORM, player, or statistics access."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from avalon_contracts.api.sim import SimJobInfo, SimJobRequest
from avalon_contracts.errors import GameError

TERMINAL = {"finished", "failed", "cancelled"}


class JobRepository:
    def __init__(self, path: Path):
        self.path = path
        self.db = None

    def open(self):
        if self.db is not None:
            return
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.fail_unfinished("服务上次退出时任务未完成，请重新提交")

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def fail_unfinished(self, message):
        for row in self.db.execute(
            "SELECT info FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchall():
            info = SimJobInfo.model_validate_json(row["info"])
            info.status, info.message = "failed", message
            self.save(info)

    def pending_count(self):
        return self.db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()[0]

    def queued(self, limit):
        return [
            r["id"]
            for r in self.db.execute(
                "SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        ]

    def create(self, owner, body: SimJobRequest, info: SimJobInfo, snapshot):
        cursor = self.db.execute(
            "INSERT INTO jobs(owner,status,info,request,snapshot) VALUES(?,?,?,?,?)",
            (
                owner,
                info.status,
                info.model_dump_json(),
                body.model_dump_json(),
                json.dumps(snapshot, ensure_ascii=False),
            ),
        )
        info.id = cursor.lastrowid
        self.save(info)
        return info

    def save(self, info: SimJobInfo, report: dict | None = None):
        self.db.execute(
            "UPDATE jobs SET status=?, info=?, report=COALESCE(?, report) WHERE id=?",
            (
                info.status,
                info.model_dump_json(),
                json.dumps(report, ensure_ascii=False) if report is not None else None,
                info.id,
            ),
        )
        self.db.commit()

    def row(self, job_id: int, owner: str | None = None):
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or (owner is not None and row["owner"] != owner):
            raise GameError("not_found", "模拟任务不存在")
        return row

    def get(self, job_id: int, owner: str | None = None) -> SimJobInfo:
        return SimJobInfo.model_validate_json(self.row(job_id, owner)["info"])

    def list(self, owner: str, limit: int = 50) -> list[SimJobInfo]:
        rows = self.db.execute(
            "SELECT info FROM jobs WHERE owner=? ORDER BY id DESC LIMIT ?", (owner, limit)
        )
        return [SimJobInfo.model_validate_json(row["info"]) for row in rows]

    def report(self, job_id: int, owner: str) -> dict:
        row = self.row(job_id, owner)
        if row["status"] != "finished":
            raise GameError("conflict", "任务尚未成功完成，暂时没有报告", status=row["status"])
        return json.loads(row["report"])

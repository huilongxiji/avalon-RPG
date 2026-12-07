"""Durable simulation jobs; no ORM, player, or statistics access."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from avalon_contracts.api.sim import SimJobInfo, SimJobRequest
from avalon_contracts.errors import GameError

TERMINAL = {"finished", "failed", "cancelled"}
MAX_TERMINAL_JOBS_PER_OWNER = 100


class JobRepository:
    def __init__(self, path: Path):
        self.path = path
        self.db: sqlite3.Connection | None = None

    def open(self):
        if self.db is not None:
            return
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.fail_unfinished("服务上次退出时任务未完成，请重新提交")
        self.prune_all()

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def fail_unfinished(self, message: str):
        assert self.db is not None
        for row in self.db.execute(
            "SELECT info FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchall():
            info = SimJobInfo.model_validate_json(row["info"])
            info.status, info.message = "failed", message
            self.save(info)

    def prune_all(self) -> None:
        """清空所有已进入终态历史任务的冗余规则快照，并裁剪超出保留上限的陈旧任务记录。"""
        assert self.db is not None
        self.db.execute(
            "UPDATE jobs SET snapshot='{}' WHERE status IN ('finished', 'failed', 'cancelled') AND snapshot != '{}'"
        )
        owners = [
            r["owner"]
            for r in self.db.execute("SELECT DISTINCT owner FROM jobs").fetchall()
        ]
        for owner in owners:
            self._prune_owner(owner)
        self.db.commit()

    def _prune_owner(self, owner: str) -> None:
        assert self.db is not None
        self.db.execute(
            """
            DELETE FROM jobs
            WHERE owner = ?
              AND status IN ('finished', 'failed', 'cancelled')
              AND id NOT IN (
                  SELECT id FROM jobs WHERE owner = ? ORDER BY id DESC LIMIT ?
              )
            """,
            (owner, owner, MAX_TERMINAL_JOBS_PER_OWNER),
        )

    def pending_count(self):
        assert self.db is not None
        return self.db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()[0]

    def queued(self, limit):
        assert self.db is not None
        return [
            r["id"]
            for r in self.db.execute(
                "SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        ]

    def create(self, owner, body: SimJobRequest, info: SimJobInfo, snapshot):
        assert self.db is not None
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
        assert self.db is not None
        if info.status in TERMINAL:
            row = self.db.execute("SELECT owner FROM jobs WHERE id=?", (info.id,)).fetchone()
            self.db.execute(
                "UPDATE jobs SET status=?, info=?, snapshot='{}', report=COALESCE(?, report) WHERE id=?",
                (
                    info.status,
                    info.model_dump_json(),
                    json.dumps(report, ensure_ascii=False) if report is not None else None,
                    info.id,
                ),
            )
            if row is not None:
                self._prune_owner(row["owner"])
        else:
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
        assert self.db is not None
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or (owner is not None and row["owner"] != owner):
            raise GameError("not_found", "模拟任务不存在")
        return row

    def get(self, job_id: int, owner: str | None = None) -> SimJobInfo:
        return SimJobInfo.model_validate_json(self.row(job_id, owner)["info"])

    def list(self, owner: str, limit: int = 50) -> list[SimJobInfo]:
        assert self.db is not None
        rows = self.db.execute(
            "SELECT info FROM jobs WHERE owner=? ORDER BY id DESC LIMIT ?", (owner, limit)
        )
        return [SimJobInfo.model_validate_json(row["info"]) for row in rows]

    def report(self, job_id: int, owner: str) -> dict:
        row = self.row(job_id, owner)
        if row["status"] != "finished":
            raise GameError("conflict", "任务尚未成功完成，暂时没有报告", status=row["status"])
        return json.loads(row["report"])

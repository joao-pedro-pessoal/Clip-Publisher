"""SQLite queue. Only local plans can be created through the dashboard."""
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .inbox import INBOX, ROOT, collect, snapshot

DATABASE = ROOT / ".publisher" / "queue.sqlite3"
LISBON = ZoneInfo("Europe/Lisbon")
HOURS = (10, 13, 17, 21)
ACCOUNTS = {"tiktok": "@clipes.cdk", "instagram": "@clipes_cdk"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS clips (
    sha256 TEXT PRIMARY KEY,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    sha256 TEXT NOT NULL REFERENCES clips,
    platform TEXT NOT NULL,
    account TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pendente' CHECK (state IN
        ('pendente','em_revisao','aprovado','agendado','publicado','erro')),
    revision INTEGER NOT NULL DEFAULT 0,
    slot TEXT,
    approved_at TEXT,
    approved_copy TEXT,
    error TEXT,
    public_url TEXT,
    PRIMARY KEY (sha256, platform, account),
    UNIQUE (platform, account, slot),
    CHECK (state NOT IN ('aprovado','agendado','publicado') OR
        (approved_at IS NOT NULL AND slot IS NOT NULL AND approved_copy IS NOT NULL)),
    CHECK ((state = 'publicado') = (public_url IS NOT NULL))
);
"""


class Conflict(ValueError):
    """The requested transition is unsafe or stale."""


def next_slot(db, sha, now):
    # Both accounts can share one reservation. Never give it to a second clip.
    taken = dict(db.execute("SELECT slot, sha256 FROM deliveries WHERE slot > ?",
                            (now.isoformat(),)))
    shared = [slot for slot, owner in taken.items() if owner == sha]
    if shared:
        return min(shared)
    day = now.date()
    while True:
        for hour in HOURS:
            candidate = datetime.combine(day, time(hour), tzinfo=LISBON)
            if candidate > now and candidate.isoformat() not in taken:
                return candidate.isoformat()
        day += timedelta(days=1)


class Queue:
    def __init__(self, database=DATABASE, inbox=INBOX):
        self.database = Path(database)
        self.inbox = Path(inbox)
        self._last_scan = None
        self.database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self, write=False):
        with closing(sqlite3.connect(self.database, timeout=30)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            # Serialize reservation and approval decisions across workers.
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def scan(self, *, if_changed=False):
        with self.connection(write=True) as db:
            entries = snapshot(self.inbox)
            if if_changed and entries == self._last_scan:
                return
            previous = {sha: json.loads(data) for sha, data in db.execute("SELECT * FROM clips")}
            for sha, item in collect(entries, previous):
                if item == previous.get(sha):
                    continue
                db.execute("""
                    INSERT INTO clips VALUES (?,?) ON CONFLICT(sha256)
                    DO UPDATE SET details=excluded.details
                """, (sha, json.dumps(item)))
                for platform, account in ACCOUNTS.items():
                    db.execute("""
                        INSERT OR IGNORE INTO deliveries(sha256,platform,account) VALUES (?,?,?)
                    """, (sha, platform, account))
                # Published receipts and ambiguous deliveries must survive rescans.
                db.execute("""
                    UPDATE deliveries SET state=?, error=?, revision=revision+1,
                        approved_at=NULL, approved_copy=NULL, slot=NULL
                    WHERE sha256=? AND state != 'publicado'
                      AND NOT (state='erro' AND approved_at IS NOT NULL)
                """, ("erro" if item["issue"] else "pendente", item["issue"], sha))
            if snapshot(self.inbox) != entries:
                raise OSError("A inbox mudou durante a leitura.")
        self._last_scan = entries

    def items(self):
        with self.connection() as db:
            clips = {sha: dict(json.loads(data), sha256=sha, deliveries=[])
                     for sha, data in db.execute("SELECT * FROM clips ORDER BY rowid")}
            for row in db.execute("SELECT * FROM deliveries ORDER BY rowid"):
                delivery = dict(row)
                if delivery["approved_copy"]:
                    delivery["approved_copy"] = json.loads(delivery["approved_copy"])
                clips[delivery.pop("sha256")]["deliveries"].append(delivery)
            return list(clips.values())

    def media_path(self, sha):
        with self.connection() as db:
            row = db.execute("SELECT details FROM clips WHERE sha256=?", (sha,)).fetchone()
        if row and not self.inbox.is_symlink():
            clip = json.loads(row[0])
            name = clip["name"]
            if clip["available"] and clip["media"] and Path(name).name == name:
                return self.inbox / name
        raise FileNotFoundError

    def change(self, sha, platform, revision, action, *, now=None):
        """One explicit reviewer action, bound to the displayed revision."""
        now = (now or datetime.now(LISBON)).astimezone(LISBON)
        key = (sha, platform, ACCOUNTS.get(platform))
        with self.connection(write=True) as db:
            row = db.execute("""
                SELECT d.*, c.details FROM deliveries d JOIN clips c USING (sha256)
                WHERE sha256=? AND platform=? AND account=? AND revision=?
            """, (*key, revision)).fetchone()
            if not row:
                raise Conflict("A fila mudou. Atualiza antes de continuar.")
            clip = json.loads(row["details"])
            if clip["issue"] or not clip["dot"]:
                raise Conflict("É necessário um vídeo válido e texto do Dot.")
            state, slot = row["state"], row["slot"]
            approval, copy = row["approved_at"], row["approved_copy"]
            if action == "review" and state == "pendente":
                state, slot = "em_revisao", next_slot(db, sha, now)
            elif action == "reset" and state in ("em_revisao", "aprovado", "agendado"):
                state, slot, approval, copy = "pendente", None, None, None
            elif action == "approve" and state == "em_revisao" and slot > now.isoformat():
                state, approval, copy = "aprovado", now.isoformat(), json.dumps(clip["dot"])
            elif action == "schedule" and state == "aprovado" and slot > now.isoformat():
                state = "agendado"
            else:
                raise Conflict("Ação inválida ou horário expirado. Volta a rever o clipe.")
            db.execute("""
                UPDATE deliveries SET state=?, slot=?, approved_at=?, approved_copy=?,
                    revision=revision+1 WHERE sha256=? AND platform=? AND account=?
            """, (state, slot, approval, copy, *key))

    def record_result(self, sha, platform, revision, *, public_url=None, uncertain=False):
        """For future verified provider callbacks only. Never exposed over HTTP."""
        account = ACCOUNTS[platform]
        if uncertain and public_url is None:
            state, error = "erro", "Envio incerto. Reconciliar antes de repetir."
        elif not uncertain and public_url:
            url = urlsplit(public_url)
            host, pattern = (("www.tiktok.com", rf"/{re.escape(account)}/video/[0-9]+/?")
                             if platform == "tiktok" else ("www.instagram.com", r"/reel/[\w-]+/?"))
            if (url.scheme != "https" or url.netloc != host
                    or not re.fullmatch(pattern, url.path) or url.query or url.fragment):
                raise Conflict("URL da publicação inválido.")
            state, error = "publicado", None
        else:
            raise Conflict("É necessária confirmação da publicação.")
        with self.connection(write=True) as db:
            updated = db.execute("""
                UPDATE deliveries SET state=?, error=?, public_url=?, revision=revision+1
                WHERE sha256=? AND platform=? AND account=? AND revision=? AND
                    (state='agendado' OR (state='erro' AND approved_at IS NOT NULL AND ?='publicado'))
            """, (state, error, public_url, sha, platform, account, revision, state))
            if updated.rowcount != 1:
                raise Conflict("Sem agendamento aprovado para este resultado.")

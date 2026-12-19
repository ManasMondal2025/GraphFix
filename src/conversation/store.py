"""SQLite-backed sessions, diagnostic cases, and conversation history."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConversationStore:
    def __init__(self, db_path: str | Path | None = None):
        default = ROOT / "data" / "conversation" / "sessions.sqlite3"
        self.db_path = Path(db_path or os.environ.get("CONVERSATION_DB", default))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    active_case_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS cases (
                    case_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    appliance TEXT,
                    model TEXT,
                    primary_symptom TEXT,
                    observations TEXT NOT NULL DEFAULT '[]',
                    fault_hypotheses TEXT NOT NULL DEFAULT '[]',
                    confirmed_fault TEXT,
                    graph_state TEXT NOT NULL DEFAULT '{}',
                    summary TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    case_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id),
                    FOREIGN KEY(case_id) REFERENCES cases(case_id)
                )
            """)
            case_columns = {row['name'] for row in db.execute('PRAGMA table_info(cases)')}
            if 'brand' not in case_columns:
                db.execute('ALTER TABLE cases ADD COLUMN brand TEXT')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(messages)')}
            if 'payload_json' not in columns:
                db.execute('ALTER TABLE messages ADD COLUMN payload_json TEXT')
                # Backfill structured legacy turns without changing their text/history.
                for row in db.execute("SELECT message_id, content FROM messages WHERE role='assistant'").fetchall():
                    try:
                        payload = json.loads(row['content'])
                        if isinstance(payload, dict):
                            db.execute('UPDATE messages SET payload_json=? WHERE message_id=?',
                                       (json.dumps(payload, ensure_ascii=False), row['message_id']))
                    except (ValueError, TypeError):
                        pass
                if db.execute('PRAGMA user_version').fetchone()[0] < 1:
                    db.execute('PRAGMA user_version=1')
            db.execute("CREATE INDEX IF NOT EXISTS idx_cases_session ON cases(session_id)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_messages_case ON messages(case_id, message_id)")

    def create_session(self, appliance=None, model=None, symptom=None, *, brand=None, draft=False):
        session_id, case_id, now = str(uuid.uuid4()), str(uuid.uuid4()), _now()
        if draft and not any((appliance, brand, model, symptom)):
            case_id = None
        with self._connect() as db:
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                       (session_id, case_id, now, now))
            if case_id:
                self._insert_case(db, case_id, session_id, appliance, brand, model, symptom, now)
        return self.get_session(session_id)

    def start_case(self, session_id, appliance=None, model=None, symptom=None, *, brand=None, draft=False):
        now, case_id = _now(), str(uuid.uuid4())
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM sessions WHERE session_id=?", (session_id,)).fetchone():
                raise KeyError("Session not found")
            db.execute("UPDATE cases SET status='closed', updated_at=? "
                       "WHERE session_id=? AND status='active'", (now, session_id))
            if draft:
                case_id = None
            else:
                self._insert_case(db, case_id, session_id, appliance, brand, model, symptom, now)
            db.execute("UPDATE sessions SET active_case_id=?, updated_at=? WHERE session_id=?",
                       (case_id, now, session_id))
        return self.get_session(session_id)

    @staticmethod
    def _insert_case(db, case_id, session_id, appliance, brand, model, symptom, now):
        db.execute("""
            INSERT INTO cases (case_id, session_id, appliance, brand, model, primary_symptom,
                               summary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (case_id, session_id, appliance, brand, model, symptom, symptom or '', now, now))

    def get_session(self, session_id):
        with self._connect() as db:
            session = db.execute("SELECT * FROM sessions WHERE session_id=?",
                                 (session_id,)).fetchone()
            if not session:
                return None
            cases = db.execute("SELECT * FROM cases WHERE session_id=? ORDER BY created_at",
                               (session_id,)).fetchall()
            active = next((dict(c) for c in cases if c["case_id"] == session["active_case_id"]), None)
            messages = db.execute("""
                SELECT message_id, case_id, role, content, payload_json, created_at FROM messages
                WHERE session_id=? AND case_id=? ORDER BY message_id DESC
            """, (session_id, session['active_case_id'])).fetchall()
        def decode_case(row):
            item = dict(row)
            item["observations"] = json.loads(item["observations"])
            item["fault_hypotheses"] = json.loads(item["fault_hypotheses"])
            item["graph_state"] = json.loads(item["graph_state"])
            return item
        return {
            "session_id": session_id,
            "active_case_id": session["active_case_id"],
            "active_case": decode_case(active) if active else None,
            "cases": [decode_case(c) for c in cases],
            "messages": [{**dict(m), "payload": json.loads(m["payload_json"]) if m["payload_json"] else None} for m in reversed(messages)],
        }

    def update_case(self, case_id, *, appliance=None, brand=None, model=None, symptom=None,
                    observation=None, fault_hypotheses=None, graph_state=None,
                    confirmed_fault=None, summary=None):
        fields, values = [], []
        for key, value in (("appliance", appliance), ("brand", brand), ("model", model),
                           ("primary_symptom", symptom), ("confirmed_fault", confirmed_fault),
                           ("summary", summary)):
            if value is not None:
                fields.append(f"{key}=?"); values.append(value)
        if observation:
            fields.append("observations=json_insert(observations, '$[#]', ?)")
            values.append(observation)
        if fault_hypotheses is not None:
            fields.append("fault_hypotheses=?"); values.append(json.dumps(fault_hypotheses))
        if graph_state is not None:
            from src.conversation.diagnostic import CaseGraph
            graph_state = CaseGraph.model_validate(graph_state).model_dump()
            if graph_state['case_id'] != case_id:
                raise ValueError('Graph belongs to another case')
            fields.append("graph_state=?"); values.append(json.dumps(graph_state))
        fields.append("updated_at=?"); values.append(_now()); values.append(case_id)
        with self._connect() as db:
            db.execute(f"UPDATE cases SET {', '.join(fields)} WHERE case_id=?", values)

    def add_message(self, session_id, case_id, role, content):
        if role not in {'user', 'assistant'}:
            raise ValueError('Invalid message role')
        with self._connect() as db:
            if not db.execute('SELECT 1 FROM cases WHERE session_id=? AND case_id=?',
                              (session_id, case_id)).fetchone():
                raise KeyError('Case not found in session')
            payload = None
            if role == 'assistant':
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, dict):
                        payload = json.dumps(parsed, ensure_ascii=False)
                except (ValueError, TypeError):
                    pass
            created_at = _now()
            db.execute("INSERT INTO messages(session_id, case_id, role, content, created_at, payload_json) VALUES (?, ?, ?, ?, ?, ?)",
                       (session_id, case_id, role, content, created_at, payload))
            db.execute("UPDATE sessions SET updated_at=? WHERE session_id=?",
                       (_now(), session_id))

        return created_at

    def recent_messages(self, case_id, limit=8):
        with self._connect() as db:
            rows = db.execute("""
                SELECT role, content FROM messages WHERE case_id=?
                ORDER BY message_id DESC LIMIT ?
            """, (case_id, limit)).fetchall()
        messages = []
        for row in reversed(rows):
            text = row['content']
            if row['role'] == 'assistant' and text.lstrip().startswith('{'):
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        text = parsed.get('text') or parsed.get('evidence_summary') or parsed.get('uncertainty') or text
                except ValueError:
                    pass
            messages.append({'role': row['role'], 'content': str(text)[:2000]})
        return messages

    def restore_case(self, session_id: str, case_id: str):
        with self._connect() as db:
            if not db.execute('SELECT 1 FROM cases WHERE session_id=? AND case_id=?',
                              (session_id, case_id)).fetchone():
                raise KeyError('Case not found in session')
            db.execute("UPDATE cases SET status='closed' WHERE session_id=?", (session_id,))
            db.execute("UPDATE cases SET status='active' WHERE case_id=?", (case_id,))
            db.execute('UPDATE sessions SET active_case_id=?, updated_at=? WHERE session_id=?',
                       (case_id, _now(), session_id))
        return self.get_session(session_id)

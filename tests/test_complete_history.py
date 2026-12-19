import json
import sqlite3
from src.conversation.store import ConversationStore


def test_additive_migration_preserves_legacy_content(tmp_path):
    path = tmp_path/'legacy.sqlite3'
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE messages (message_id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, case_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)')
    legacy = json.dumps(dict(text='Existing response', answer={'repair_steps': []}, sources=[{'id':'S1'}]))
    db.execute('INSERT INTO messages(session_id,case_id,role,content,created_at) VALUES (?,?,?,?,?)', ('old-session','old-case','assistant',legacy,'old-time'))
    db.commit();db.close()
    ConversationStore(path)
    db=sqlite3.connect(path)
    content,payload=db.execute('SELECT content,payload_json FROM messages').fetchone()
    assert content==legacy
    assert json.loads(payload)['sources']==[{'id':'S1'}]
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    db.close()


def test_complete_history_is_separate_from_bounded_llm_context(tmp_path):
    store = ConversationStore(tmp_path/'cases.sqlite3')
    state=store.create_session();sid,cid=state['session_id'],state['active_case_id']
    for index in range(205):
        store.add_message(sid,cid,'user',f'observation {index}')
    payload=dict(text='Full response', answer=dict(repair_steps=[dict(instruction=str(i),citations=[f'S{i}']) for i in range(30)]),
                 sources=[dict(id=f'S{i}', text='source text') for i in range(30)], safety={'blocked':False})
    store.add_message(sid,cid,'assistant',json.dumps(payload))
    restored=ConversationStore(store.db_path).get_session(sid)
    assert len(restored['messages'])==206
    assert restored['messages'][-1]['payload']==payload
    assert len(store.recent_messages(cid))==8

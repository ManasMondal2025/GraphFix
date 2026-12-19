from src.conversation.store import ConversationStore


def test_session_preserves_case_and_starts_separate_case(tmp_path):
    store = ConversationStore(tmp_path / "sessions.sqlite3")
    state = store.create_session(model="Washer Model 100", symptom="drum does not rotate")
    session_id = state["session_id"]
    first_case_id = state["active_case_id"]

    store.add_message(session_id, first_case_id, "user", "How do I inspect the belt?")
    store.update_case(first_case_id, observation="Belt appears intact")

    restored = store.get_session(session_id)
    assert restored["active_case"]["case_id"] == first_case_id
    assert restored["active_case"]["primary_symptom"] == "drum does not rotate"
    assert restored["active_case"]["observations"] == ["Belt appears intact"]
    assert restored["messages"][0]["content"] == "How do I inspect the belt?"

    next_state = store.start_case(session_id, model="Fridge Model 200", symptom="not cooling")
    assert next_state["active_case"]["case_id"] != first_case_id
    assert next_state["active_case"]["model"] == "Fridge Model 200"
    assert len(next_state["cases"]) == 2
    assert next(c for c in next_state["cases"] if c["case_id"] == first_case_id)["status"] == "closed"

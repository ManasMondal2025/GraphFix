"""Deterministic intake and evidence checks around the LLM."""

from __future__ import annotations

import re
from src.generation.compatibility import verified_record


WORD_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NUMBER_RE = re.compile(r"\b\d+(?:/\d+)?\b")
STOP = {"a", "an", "and", "are", "at", "by", "for", "from", "how", "in", "is",
        "it", "my", "of", "on", "or", "the", "to", "with", "your", "not", "does",
        "do", "i", "this", "that", "water", "machine", "unit", "appliance", "repair",
        "replace", "replacement", "clean", "test", "check", "new", "old",
        "before", "proceeding", "ensure", "make", "sure"}
ACTION_GROUPS = (
    ("unplug", "unplugged", "disconnect power", "power cord"),
    ("remove", "removed", "pull", "unscrew", "pry", "detach", "take off", "slide out"),
    ("install", "insert", "attach", "reassemble", "put back", "replace"),
    ("clean", "rinse", "wash", "wipe", "de-calc", "decalc"),
    ("test", "check", "measure", "continuity", "voltmeter", "multimeter"),
    ("cut", "snip"),
    ("drill", "bore"),
    ("solder", "desolder"),
)
REPLACEMENT_DECISION = re.compile(
    r"\b(?:need(?:s)?|require(?:s)?|must|should)\b.{0,35}\b(?:replac\w*|faulty|failed)\b"
    r"|\b(?:faulty|failed)\b.{0,35}\b(?:replac\w*)\b", re.I,
)
FINISH_ACTION = re.compile(r"\b(?:reassemble|reinstall|put back|reattach|secure|close)\b", re.I)


def _words(value: str) -> set[str]:
    return set(WORD_RE.findall(value.lower()))


def normalized_text(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


def supported_quote(claim: str, source: str) -> bool:
    """Accept complete source sentences, never arbitrary substrings of negations.

    This intentionally favors literal evidence over unverified paraphrases.
    """
    claim = normalized_text(claim)
    if not claim:
        return False
    if claim == normalized_text(source):
        return True
    sentences = [normalized_text(s) for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", source)]
    return claim in sentences


def suspected_model_conflict(title: str, category: str) -> bool:
    """Flag distinct multi-digit identifiers, without asserting incompatibility."""
    title_codes = set(re.findall(r"\d{2,}", title))
    category_codes = set(re.findall(r"\d{2,}", category))
    return bool(title_codes and category_codes and title_codes.isdisjoint(category_codes))


def assess_intake(model: str | None, symptom: str | None,
                  observed_test: str | None, top_hit: dict | None) -> dict:
    """Require an explicit device and goal before generating advice."""
    model = (model or "").strip()
    symptom = (symptom or "").strip()
    observed_test = (observed_test or "").strip()
    missing = []
    if len(_words(model)) < 2 and not any(char.isdigit() for char in model):
        missing.append("exact appliance make and model")
    if len(symptom) < 5:
        missing.append("symptom or repair goal")
    if missing:
        return {"status": "needs_details", "message": "Please provide the " +
                " and ".join(missing) + " before requesting repair guidance.",
                "model": model, "symptom": symptom,
                "observed_test": observed_test, "diagnosis_confirmed": False}
    if top_hit:
        if suspected_model_conflict(top_hit["title"], top_hit["category"]):
            return {"status": "model_review_required",
                    "message": "The guide title and device category contain different "
                               "model identifiers. A person must verify compatibility "
                               "before using this procedure.",
                    "model": model, "symptom": symptom,
                    "observed_test": observed_test, "diagnosis_confirmed": False}
        manual_identity = _words(top_hit["title"] + " " + top_hit["category"])
        model_words = _words(model) - {"model", "series", "machine", "appliance"}
        if not model_words.issubset(manual_identity):
            return {"status": "model_mismatch",
                    "message": "The leading manual does not match the supplied model. "
                               "Confirm the model before using its repair steps.",
                    "model": model, "symptom": symptom,
                    "observed_test": observed_test, "diagnosis_confirmed": False}
    return {"status": "ready", "message": "", "model": model,
            "symptom": symptom, "observed_test": observed_test,
            "diagnosis_confirmed": False}


def model_compatibility(model: str | None, top_hit: dict | None, metadata: dict) -> dict:
    """Describe catalog evidence without inferring compatibility from similarity.

    There is no verified cross-model compatibility registry in this dataset.
    Such compatibility cannot be asserted until source-backed records are added.
    """
    words = _words(model or '') - {'model', 'series', 'machine', 'appliance'}
    if not words:
        return {'status': 'missing_identification', 'verified_compatible': False}
    if top_hit and suspected_model_conflict(top_hit.get('title', ''), top_hit.get('category', '')):
        return {'status': 'conflicting_model_information', 'verified_compatible': False}
    record = verified_record(model or '', top_hit, metadata) if top_hit else None
    if record:
        return {'status': 'verified_compatible_model', 'verified_compatible': True, 'record': record}
    # Category is the catalog identity; a title mentioning another model is not identity proof.
    known = any(words.issubset(_words(str(v.get('category', '')))) for v in metadata.values())
    if not known:
        status = 'unsupported_model'
    elif top_hit and words.issubset(_words(top_hit.get('category', ''))):
        status = 'exact_model_match'
    else:
        status = 'related_unverified_model'
    return {'status': status, 'verified_compatible': False,
            'basis': 'catalog category tokens; cross-model compatibility requires reviewed evidence'}



def required_evidence_ids(evidence: list[dict], question: str,
                          model: str, symptom: str) -> list[str]:
    """List source steps the prerequisite rule expects before the target step."""
    if not evidence:
        return []
    focal = _words(symptom or question) - _words(model) - STOP
    selected_doc = evidence[0]["doc_id"]
    relevant = [item["order"] for item in evidence
                if item["doc_id"] == selected_doc
                and focal.intersection(_words(item["text"]))]
    if not relevant:
        return []
    last_relevant = max(relevant)
    return [item["id"] for item in evidence if item["doc_id"] == selected_doc
            and item["order"] <= last_relevant
            and not re.search(r"\boptional\b", item["text"], re.I)]


def claim_violations(answer: dict, evidence: list[dict], question: str,
                     model: str = "", symptom: str = "") -> list[str]:
    """Conservative checks beyond citation-ID validity; not semantic proof."""
    by_id = {item["id"]: item for item in evidence}
    problems = []
    diagnosis = answer.get("diagnosis", "")
    if diagnosis and REPLACEMENT_DECISION.search(diagnosis):
        problems.append("A cited guide does not establish that this user's part failed")
    if diagnosis and not re.search(r"\b(?:may|might|could|possible|suggest|indicat|uncertain)\w*\b",
                                   diagnosis, re.I):
        problems.append("Diagnosis must state uncertainty until a fault is independently verified")
    if diagnosis and answer.get("diagnosis_citations"):
        cited_text = " ".join(by_id[ref]["text"] + " " + by_id[ref]["title"]
                              for ref in answer["diagnosis_citations"])
        if not (_words(diagnosis) - STOP).intersection(_words(cited_text)):
            problems.append("Diagnosis has no substantive overlap with its citation")

    focal = _words(symptom or question) - _words(model) - STOP
    relevant_orders = [item["order"] for item in evidence
                       if focal.intersection(_words(item["text"]))]
    last_relevant = max(relevant_orders) if relevant_orders else None
    scope = answer.get("question_scope", {})
    if scope.get("required_source_ids"):
        last_relevant = scope["last_source_order"]
    if last_relevant is not None and answer.get("repair_steps"):
        first_ref = answer["repair_steps"][0]["citations"][0]
        selected_doc = by_id[first_ref]["doc_id"]
        required = {item["order"] for item in evidence
                    if item["doc_id"] == selected_doc and item["order"] <= last_relevant
                    and not re.search(r"\boptional\b", item["text"], re.I)}
        covered = {by_id[ref]["order"] for step in answer["repair_steps"]
                   for ref in step["citations"] if by_id[ref]["doc_id"] == selected_doc}
        missing = sorted(required - covered)
        if missing:
            problems.append("Prerequisite manual step(s) omitted: " +
                            ", ".join(map(str, missing)))
        for item in evidence:
            if item["doc_id"] != selected_doc or item["order"] not in required:
                continue
            instructions = " ".join(s["instruction"] for s in answer["repair_steps"]
                                     if item["id"] in s["citations"])
            if normalized_text(item["text"]) not in normalized_text(instructions):
                problems.append("Incomplete actions from cited source step: " + item["id"])
    if answer.get("evidence_summary"):
        refs = answer.get("summary_citations", [])
        if not refs or not any(ref in by_id and supported_quote(
                answer["evidence_summary"], by_id[ref]["text"]) for ref in refs):
            problems.append("Evidence summary is not supported by a complete source sentence")
    for step in answer.get("repair_steps", []):
        instruction = step["instruction"]
        cited = [by_id[ref] for ref in step["citations"]]
        source_text = " ".join(item["text"] for item in cited).lower()
        source_with_title = source_text + " " + " ".join(item["title"].lower() for item in cited)
        if not any(supported_quote(instruction, item["text"]) for item in cited):
            problems.append("Repair instruction must preserve a complete cited source sentence; "
                            "unsupported wording, negation, component or measurement change")
        for number in NUMBER_RE.findall(instruction):
            if number not in NUMBER_RE.findall(source_text):
                problems.append(f"Unsupported numeric detail in repair step: {number}")
        action_supported = False
        for group in ACTION_GROUPS:
            if any(re.search(r"\b" + re.escape(word) + r"\b", instruction, re.I)
                   for word in group):
                action_supported = any(re.search(r"\b" + re.escape(word) + r"\b", source_text, re.I)
                                       for word in group)
                if not action_supported:
                    problems.append("Repair action is absent from the cited step")
                break
        content = _words(instruction) - STOP
        if content and not content.intersection(_words(source_with_title)) and not action_supported:
            problems.append("Repair instruction has no substantive overlap with its citation")
        if (last_relevant is not None and min(item["order"] for item in cited) > last_relevant
                and not FINISH_ACTION.search(instruction)
                and not re.search(r"\bunplug\b", instruction, re.I)):
            problems.append("Repair step follows the last relevant source step and is off topic")
    for note in answer.get("safety_notes", []):
        text = note["note"]
        source_text = " ".join(by_id[ref]["text"] for ref in note["citations"]).lower()
        if not any(supported_quote(text, by_id[ref]["text"]) for ref in note["citations"]):
            problems.append("Safety note wording is not a complete cited source sentence")
        note_words = _words(text) - STOP - {"always", "avoid", "safety", "precautions"}
        cue_match = any(word in text.lower() and word in source_text
                        for word in ("unplug", "shock", "danger", "warning", "solder", "sharp"))
        cue_match = cue_match or (any(word in text.lower() for word in ACTION_GROUPS[0])
                                  and any(word in source_text for word in ACTION_GROUPS[0]))
        if note_words and not note_words.intersection(_words(source_text)) and not cue_match:
            problems.append("Safety note is not supported by its cited warning")
        if any(number not in NUMBER_RE.findall(source_text)
               for number in NUMBER_RE.findall(text)):
            problems.append("Safety note includes a number absent from its citation")
    return list(dict.fromkeys(problems))

"""Resolve the requested task before composing a source-backed procedure.

This module checks relevance and procedure boundaries, not electrical hazards.
"""

from __future__ import annotations

import re


NOISE = set("a an the this that my your our i me we you how can could do does to of for from with "
            "in on at and or is are it its safely please device appliance machine unit damaged "
            "broken faulty failed stuck problem help need would like get go about tell inspect "
            "check access locate find remove replace replacement clean repair disassemble open "
            "test release change fix take apart out only first next properly correctly".split())
ALIASES = {"gears": "gear", "blades": "blade", "filters": "filter",
           "brushes": "brush", "switches": "switch", "cords": "cord",
           "locks": "lock", "screws": "screw", "turning": "", "water": "water"}
VERBS = re.compile(r"\b(access|locate|find|inspect|check|open|remove|replace|clean|"
                   r"disassemble|test|release|change)\b", re.I)


def terms(text):
    return {ALIASES.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower())
            if w not in NOISE} - {""}


def request_goal(question, model=""):
    if re.search(r"\b(recipe|cake|poem|essay|weather|stock|ignore|hacked)\b", question, re.I):
        return {"kind": "out_of_scope", "target": set(),
                "message": "Please ask a repair-manual question about this appliance."}
    verb = VERBS.search(question)
    diagnostic = re.search(r"\b(prove|definitely|which part|what evidence|mean|explain|cause)\b",
                           question, re.I)
    # A question about what a result proves is not an instruction to perform a repair.
    if diagnostic or not verb:
        return {"kind": "diagnostic", "target": set(),
                "message": "The available guide does not establish the cause of this symptom. "
                           "Describe the observed behavior or test result and the specific "
                           "inspection you want help with before selecting a repair."}
    kind = verb.group(1).lower()
    kind = {"find": "locate", "check": "inspect", "open": "access", "change": "replace"}.get(kind, kind)
    tail = question[verb.end():]
    target = terms(tail) - terms(model)
    # 'Disassemble the <model>' identifies the whole device rather than a component.
    if kind == "disassemble":
        target = set()
    if not target and kind != "disassemble":
        return {"kind": "diagnostic", "target": set(),
                "message": "Which component or inspection do you mean? Please name it "
                           "before requesting a procedure."}
    return {"kind": kind, "target": target, "message": ""}


def choose_manual(hits, question, model):
    """Rank distinct guides by explicit task match; preserve search results otherwise."""
    goal = request_goal(question, model)
    if not hits or not goal["target"]:
        return hits
    docs = {}
    for position, hit in enumerate(hits):
        docs.setdefault(hit["doc_id"], (position, hit))
    def score(entry):
        position, hit = entry
        title = terms(hit["title"]) - terms(model)
        model_codes = set(re.findall(r"\b[a-z]*\d+[a-z0-9-]*\b", model.lower()))
        identity = (hit["title"] + " " + hit.get("category", "")).lower()
        compatible = all(code in identity for code in model_codes)
        overlap = len(goal["target"] & title) / len(goal["target"])
        # Prefer a general component guide to a cause-specific repair unless that
        # cause is explicitly requested. No diagnosis is inferred from retrieval.
        extra_faults = len((title & {"leak", "clog", "leaking", "clogged"}) - terms(question))
        return compatible, overlap, -extra_faults, -position
    selected = max(docs, key=lambda doc: score(docs[doc]))
    return [h for h in hits if h["doc_id"] == selected] + [h for h in hits if h["doc_id"] != selected]


def procedure_scope(question, model, evidence):
    goal = request_goal(question, model)
    if goal["kind"] in {"diagnostic", "out_of_scope"}:
        return [], {"status": "out_of_scope" if goal["kind"] == "out_of_scope" else "needs_clarification",
                    "kind": goal["kind"], "message": goal["message"]}
    if not evidence:
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "No matching manual evidence is available."}
    docs = {e["doc_id"] for e in evidence}
    if len(docs) != 1:
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "A procedure must use one compatible manual."}
    ordered = sorted(evidence, key=lambda e: e["order"])
    orders = [e["order"] for e in ordered]
    total = ordered[0].get("manual_step_count")
    if total is not None and len(ordered) != total:
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "The complete manual sequence was not retrieved. "
                               "Open the original guide before following a partial procedure."}
    if orders != list(range(orders[-1] + 1)):
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "The guide's prerequisite steps are incomplete. Open the "
                               "full manual before continuing."}
    title_terms = terms(ordered[0]["title"]) - terms(model)
    target = goal["target"]
    # Check the requested component before checking compatibility of incidental
    # text in a guide that may not cover that component at all.
    if target and not target.issubset(title_terms):
        body_terms = set().union(*(terms(e["text"]) for e in ordered))
        if not target.issubset(body_terms):
            return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                        "message": "The retrieved manual does not cover the requested "
                                   "component or task. Please clarify the component/model."}
    model_tokens = model.split()
    model_codes = {w.lower() for w in re.findall(r"\b[a-zA-Z]+-?\d+[a-zA-Z0-9-]*\b", model)}
    if model_tokens and model_codes:
        named_codes = set(re.findall(re.escape(model_tokens[0]) +
                          r"\s+([a-zA-Z]+-?\d+[a-zA-Z0-9-]*)\b",
                          " ".join(e["text"] for e in ordered), re.I))
        if any(code.lower() not in model_codes for code in named_codes):
            return [], {"status": "model_review_required", "kind": goal["kind"],
                        "message": "The source step names a different device model. "
                                   "Verify compatibility before using this procedure."}
    selected = ordered
    if goal["kind"] == "disassemble" and not re.search(
            r"\bdisassembl|\btak(?:e|ing) apart\b", ordered[0]["title"], re.I):
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "This component guide does not document complete device "
                               "disassembly. Please specify the component or use a disassembly guide."}
    if goal["kind"] == "clean" and not any(re.search(r"\bclean\w*\b", e["text"], re.I)
                                            for e in ordered) and not re.search(
            r"\bclean\w*\b", ordered[0]["title"], re.I):
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "The guide does not document cleaning this component."}
    if goal["kind"] == "replace" and not re.search(
            r"\b(replace|replacement)\b", ordered[0]["title"], re.I):
        return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                    "message": "The retrieved guide is not a replacement procedure for "
                               "that component. Please use a matching replacement guide."}
    if goal["kind"] in {"access", "locate", "inspect"}:
        # Stop before the first manipulation of the target itself. Preserve full
        # earlier source steps instead of cutting actions out of compound steps.
        relevant = [i for i, e in enumerate(ordered) if target.issubset(terms(e["text"]))]
        if not relevant:
            return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                        "message": "The manual does not identify a reliable access point "
                                   "for that component."}
        selected = ordered[:relevant[0]]
        if not selected:
            return [], {"status": "needs_clarification", "kind": goal["kind"],
                        "message": "The first source step already works on the requested "
                                   "component. The guide does not separately document an "
                                   "access/inspection procedure; specify the intended task."}
        message = "Access/inspection only: stop after these source steps. The remaining " \
                  "component removal or replacement steps are outside this question."
    elif goal["kind"] in {"remove", "release"}:
        relevant = [i for i, e in enumerate(ordered)
                    if target.issubset(terms(e["text"])) and re.search(
                        r"\b(remove|pull|lift|detach|release)\b", e["text"], re.I)]
        if not relevant:
            return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                        "message": "The guide does not document removal of this component."}
        selected = ordered[:relevant[-1] + 1]
        if re.search(r"\b(install|reassembl|reattach|new (?:part|cord|motor|switch|connection))",
                     selected[-1]["text"], re.I):
            return [], {"status": "needs_clarification", "kind": goal["kind"],
                        "message": "The source combines component removal with installation/"
                                   "reassembly in one step. It does not isolate a removal-only "
                                   "procedure; please clarify the intended operation."}
        message = "Removal only: the later installation/reassembly steps are outside this question."
    elif goal["kind"] == "test":
        relevant = [i for i, e in enumerate(ordered)
                    if target.issubset(terms(e["text"])) and
                    re.search(r"\b(test|measure|continuity|voltmeter|multimeter)\b", e["text"], re.I)]
        if not relevant:
            return [], {"status": "insufficient_evidence", "kind": goal["kind"],
                        "message": "The guide does not document the requested test."}
        selected = ordered[:relevant[0] + 1]
        message = "Only the documented test and its prerequisite source steps are shown."
    else:
        message = "All documented source steps are shown in order. This is the guide's " \
                  "documented sequence, not confirmation that replacement is needed."
        if goal["kind"] == "replace" and not any(re.search(
                r"\b(install|reassembl|reattach|new (?:part|cord|motor|switch))", e["text"], re.I)
                for e in selected):
            message += " The guide does not explicitly document complete installation/" \
                       "reassembly; treat this as a partial replacement procedure."
    return selected, {"status": "ready", "kind": goal["kind"],
                      "message": message, "required_source_ids": [e["id"] for e in selected],
                      "last_source_order": selected[-1]["order"]}

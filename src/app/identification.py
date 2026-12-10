"""Offer catalog labels for identification without exposing repair procedures."""
import re


GENERIC = {"unknown", "model", "not", "known", "dont", "know", "my", "the",
           "appliance", "coffee", "maker", "machine", "vacuum", "cleaner", "blender"}


def needs_identification(model, metadata):
    value = (model or "").strip().lower()
    if not value or re.search(r"\b(unknown|unsure|not known|don't know)\b", value):
        return True
    if re.search(r"\d", value):
        return False
    words = set(re.findall(r"[a-z0-9]+", value)) - GENERIC
    if len(words) <= 1:
        return True
    return not any(info["category"].lower() == value for info in metadata.values())


def identify_models(model, metadata):
    words = set(re.findall(r"[a-z0-9]+", (model or "").lower())) - GENERIC
    labels = {}
    for info in metadata.values():
        label = info["category"]
        tokens = set(re.findall(r"[a-z0-9]+", label.lower()))
        if words and not words.intersection(tokens):
            continue
        # Keep generic categories available as reference titles, but never present
        # them as confirmed model identities that unlock a repair procedure.
        has_code = bool(re.search(r"\d", label))
        if label not in labels:
            labels[label] = {"label": label, "has_model_code": has_code,
                             "example_manual": info["title"], "source_url": info["source_url"],
                             "manual_count": 0, "docs": set()}
        labels[label]["docs"].add(info["doc_id"])
    candidates = []
    for entry in sorted(labels.values(), key=lambda x: (not x["has_model_code"], x["label"])):
        entry["manual_count"] = len(entry.pop("docs"))
        candidates.append(entry)
    return {"message": "Check the product label for the model number and compare it with "
                        "the labels below. These are catalog candidates, not identification "
                        "of your appliance. Confirm a matching model before using a procedure.",
            "candidates": candidates[:12] if words else [],
            "candidate_count": len(candidates) if words else 0,
            "needs_brand": not words,
            "follow_up": "What brand and appliance type is it? What happens when you "
                         "try to start it: no power, lights on but no operation, or an error code?"}

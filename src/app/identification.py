"""Offer catalog labels for identification without exposing repair procedures."""
import re
from difflib import SequenceMatcher


GENERIC = {"unknown", "model", "not", "known", "dont", "know", "my", "the",
           "appliance", "coffee", "maker", "machine", "vacuum", "cleaner", "blender"}

# Generic device nouns stripped only when matching against specific catalog categories
# so inputs like "Roomba 4100 vacuum" or "Keurig K75 coffee maker" link naturally.
APPLIANCE_NOISE = {
    "appliance", "machine", "unit", "device", "model", "series", "system",
    "vacuum", "cleaner", "robot", "robotic", "upright", "handheld",
    "coffee", "maker", "brewer", "brewing", "espresso", "machine",
    "washer", "washing", "dryer", "dishwasher", "microwave", "oven", "stove",
    "refrigerator", "fridge", "freezer", "blender", "mixer", "chopper",
    "fan", "mop", "steam", "kettle", "toaster", "scale", "disposal",
}

# Generic product descriptors should not match unrelated catalog appliances via
# single-word overlap (e.g. "Electric Kettle" matching "Electric Blender Stick").
DESCRIPTOR_NOISE = {
    "electric", "electronic", "stainless", "steel", "plastic", "glass",
    "plus", "mini", "pro", "deluxe", "digital", "smart", "automatic", "auto",
    "compact", "portable", "heavy", "duty", "original", "classic", "go",
    "new", "old", "kitchen", "home", "cordless", "wireless", "corded",
}


def _norm_tokens(text: str) -> list[str]:
    cleaned = re.sub(r"['\u2019]", "", (text or "").lower())
    return re.findall(r"[a-z0-9]+", cleaned)


def _model_codes(tokens: list[str] | set[str]) -> set[str]:
    return {t for t in tokens if any(c.isdigit() for c in t)}


def _catalog_entries(metadata: dict) -> list[dict]:
    by_label: dict[str, dict] = {}
    for info in metadata.values():
        label = str(info.get("category", "")).strip()
        if not label:
            continue
        entry = by_label.get(label)
        if entry is None:
            tokens = set(_norm_tokens(label))
            entry = {
                "label": label,
                "tokens": tokens,
                "codes": _model_codes(tokens),
                "core_tokens": tokens - APPLIANCE_NOISE,
                "doc_ids": set(),
            }
            by_label[label] = entry
        if info.get("doc_id") is not None:
            entry["doc_ids"].add(str(info["doc_id"]))
    return list(by_label.values())


def resolve_catalog_model(model: str | None, appliance: str | None, metadata: dict) -> dict:
    """Link a natural user model/appliance string to catalog categories without guessing."""
    raw_model = (model or "").strip()
    raw_appliance = (appliance or "").strip()
    if not raw_model or re.search(r"\b(unknown|unsure|not known|don'?t know)\b", raw_model, re.I):
        # Allow brand/appliance candidates if appliance or generic words exist
        probe = raw_model or raw_appliance
        probe_tokens = set(_norm_tokens(probe)) - GENERIC - DESCRIPTOR_NOISE
        entries = _catalog_entries(metadata)
        if probe_tokens:
            matches = [e["label"] for e in entries if probe_tokens & e["tokens"]]
            if matches:
                return {"status": "ambiguous", "matched_label": None, "categories": set(),
                        "doc_ids": set(), "candidates": sorted(matches)[:12]}
        return {"status": "missing", "matched_label": None, "categories": set(),
                "doc_ids": set(), "candidates": []}

    user_tokens = set(_norm_tokens(raw_model)) - {"model", "series", "machine", "appliance"}
    user_core = user_tokens - APPLIANCE_NOISE
    user_codes = _model_codes(user_tokens)
    entries = _catalog_entries(metadata)
    if not entries:
        return {"status": "unsupported", "matched_label": None, "categories": set(),
                "doc_ids": set(), "candidates": []}

    # 1. Exact case/apostrophe-insensitive category match (handles non-numeric categories too)
    norm_raw = " ".join(_norm_tokens(raw_model))
    exact_norm = [e for e in entries if " ".join(_norm_tokens(e["label"])) == norm_raw]
    if len(exact_norm) == 1:
        e = exact_norm[0]
        return {"status": "exact", "matched_label": e["label"],
                "categories": {e["label"]}, "doc_ids": set(e["doc_ids"]), "candidates": []}

    # 2. If the user supplied numeric/alphanumeric model code(s), they must match catalog codes
    if user_codes:
        code_matches = []
        for e in entries:
            if not e["codes"]:
                continue
            # Require all user model codes to match category codes (or joined hyphenless form)
            ordered_tokens = _norm_tokens(e['label'])
            punctuation_codes = {a+b for a,b in zip(ordered_tokens, ordered_tokens[1:])
                                 if a.isalpha() and b.isdigit()}
            codes_ok = all(c in e['codes'] or c in punctuation_codes for c in user_codes)
            if not codes_ok:
                continue
            # Also require any non-code, non-generic brand/series tokens to appear in category
            non_code_user = user_core - user_codes
            if non_code_user and not non_code_user.issubset(e["tokens"]):
                continue
            # Prevent a bare number alone matching unrelated brands if brand words disagree
            if len(non_code_user) == 0 and len(user_codes) == 1 and len(next(iter(user_codes))) <= 3:
                # Short code like "100" without brand needs confirmation if multiple brands match
                pass
            code_matches.append(e)
        if len(code_matches) == 1:
            e = code_matches[0]
            return {"status": "exact", "matched_label": e["label"],
                    "categories": {e["label"]}, "doc_ids": set(e["doc_ids"]), "candidates": []}
        if len(code_matches) > 1:
            return {"status": "ambiguous", "matched_label": None, "categories": set(),
                    "doc_ids": set(), "candidates": sorted(e["label"] for e in code_matches)[:12]}
        return {"status": "unsupported", "matched_label": None, "categories": set(),
                "doc_ids": set(), "candidates": []}

    # 3. No digits in user model string (e.g., "Bissell Pet Hair Eraser" or just "Roomba")
    search_tokens = user_core or user_tokens
    subset_matches = [e for e in entries if search_tokens and search_tokens.issubset(e["tokens"])]
    if len(subset_matches) == 1 and len(search_tokens) >= 2 and not subset_matches[0]['codes']:
        e = subset_matches[0]
        return {"status": "exact", "matched_label": e["label"],
                "categories": {e["label"]}, "doc_ids": set(e["doc_ids"]), "candidates": []}
    if subset_matches:
        return {"status": "ambiguous", "matched_label": None, "categories": set(),
                "doc_ids": set(), "candidates": sorted(e["label"] for e in subset_matches)[:12]}

    overlap_tokens = search_tokens - DESCRIPTOR_NOISE
    overlap_matches = [e for e in entries if overlap_tokens and (overlap_tokens & e["core_tokens"])]
    if overlap_matches:
        return {"status": "ambiguous", "matched_label": None, "categories": set(),
                "doc_ids": set(), "candidates": sorted(e["label"] for e in overlap_matches)[:12]}

    return {"status": "unsupported", "matched_label": None, "categories": set(),
            "doc_ids": set(), "candidates": []}


def extract_model_from_text(text: str, metadata: dict) -> str | None:
    """Find an explicit catalog model label or distinctive brand+code mentioned in chat."""
    if not text:
        return None
    norm_text = " ".join(_norm_tokens(text))
    text_tokens = set(_norm_tokens(text))
    entries = _catalog_entries(metadata)
    # Prefer full label matches (with digits or >= 3 words)
    full_matches = []
    for e in entries:
        norm_label = " ".join(_norm_tokens(e["label"]))
        if not norm_label:
            continue
        if (e["codes"] or len(e["tokens"]) >= 3) and re.search(
            r"(?<!\w)" + re.escape(norm_label) + r"(?!\w)", norm_text
        ):
            full_matches.append(e["label"])
    if full_matches:
        return max(full_matches, key=len)
    # Next, check distinctive brand + model-code token matches (e.g. "Roomba 4100" -> "iRobot Roomba 4100")
    code_hits = []
    for e in entries:
        if not e["codes"]:
            continue
        if e["codes"] <= text_tokens and (e["core_tokens"] - e["codes"]) & text_tokens:
            code_hits.append(e["label"])
    if len(code_hits) == 1:
        return code_hits[0]
    return None


def needs_identification(model, metadata):
    value = (model or "").strip().lower()
    if not value or re.search(r"\b(unknown|unsure|not known|don't know)\b", value):
        return True
    if re.search(r"\d", value):
        return False
    words = set(re.findall(r"[a-z0-9]+", value)) - GENERIC
    if len(words) <= 1:
        return True
    norm_val = " ".join(_norm_tokens(value))
    return not any(
        info["category"].lower() == value or " ".join(_norm_tokens(info["category"])) == norm_val
        for info in metadata.values()
    )


def identify_models(model, metadata):
    words = set(re.findall(r"[a-z0-9]+", (model or "").lower())) - GENERIC
    labels = {}
    for info in metadata.values():
        label = info["category"]
        tokens = set(re.findall(r"[a-z0-9]+", label.lower()))
        similarity = SequenceMatcher(None, ' '.join(sorted(words)), ' '.join(sorted(tokens))).ratio()
        if words and not words.intersection(tokens) and similarity < 0.55:
            continue
        # Keep generic categories available as reference titles, but never present
        # them as confirmed model identities that unlock a repair procedure.
        has_code = bool(re.search(r"\d", label))
        if label not in labels:
            labels[label] = {"label": label, "has_model_code": has_code,
                             "example_manual": info["title"], "source_url": info["source_url"],
                             "manual_count": 0, "docs": set(), "similarity": similarity,
                             "match_basis": "catalog suggestion; confirm product label",
                             "identifiable": bool(tokens - APPLIANCE_NOISE)}
        labels[label]["docs"].add(info["doc_id"])
    candidates = []
    for entry in sorted(labels.values(), key=lambda x: (-x['similarity'], not x['has_model_code'], x['label'])):
        entry["manual_count"] = len(entry.pop("docs"))
        candidates.append(entry)
    shown = candidates[:12] if words else []
    msg = (
        "Check the product label for the model number and compare it with the catalog candidates below before using a procedure."
        if shown
        else "Please tell me the appliance brand and model printed on the label (for example: iRobot Roomba 4100 or Keurig K75)."
    )
    return {"message": msg,
            "candidates": shown,
            "candidate_count": len(candidates) if words else 0,
            "needs_brand": not words,
            "follow_up": "What brand and appliance type is it? What happens when you "
                         "try to start it: no power, lights on but no operation, or an error code?"}

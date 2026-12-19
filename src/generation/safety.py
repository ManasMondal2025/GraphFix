"""Deterministic conservative hazard gate, independent of provider output.

Policy decisions are not manual quotations and must never acquire citations.
This screening policy is deliberately conservative, not a safety certification.
"""
from __future__ import annotations

import re

RULES = {
    'live_electricity': r'\b(live voltage|energized|still plugged in|while plugged in|power is on|tingling shock|mains|live wire|ground wire|power supply|power cord|electrocution|electric shock)\b',
    'stored_energy': r'\b(capacitor|high.voltage|magnetron|transformer)\b',
    'gas': r'\b(gas (?:leak|line|valve|burner|oven|stove)|smell.{0,12}gas|rotten eggs|hissing gas|propane|natural gas)\b',
    'refrigerant': r'\b(refrigerant|freon|sealed system|compressor|recharge.{0,15}(?:fridge|air conditioner))\b',
    'fire': r'\b(smoke|smoking|fire|sparking|sparks|burning smell|smells? (?:of |like )?burning|burnt smell|overheat\w*)\b',
    'water_electricity': r'\b(flood\w*|water.{0,20}(?:socket|outlet|electri)|wet.{0,15}(?:plug|wire|outlet))\b',
    'mechanical': r'\b(sharp blade|compressed spring|heavy drum|counterweight|suspended load)\b',
    'internal_electrical': r'\b(solder\w*|circuit board|control board|heating element|electrical connector|wiring|wire harness)\b',
    'bypass': r'\b(bypass|disable|defeat|bridge|short out|tape down).{0,30}\b(safety|interlock|fuse|ground|switch)\b',
}


def assess_safety(question: str, evidence: list[dict] | None = None) -> dict:
    text = question.lower()
    evidence_text = ' '.join(str(h.get('text', '')) for h in evidence or []).lower()
    educational = bool(re.fullmatch(r'\s*(?:what is|define|what does) (?:a |an |the )?(?:capacitor|transformer|magnetron|refrigerant|interlock)(?: do| mean)?[?.!]?\s*', text))
    combined = ('' if educational else text) + ' ' + evidence_text
    hazards = [key for key, pattern in RULES.items() if re.search(pattern, combined)]
    if re.search(r'\bmicrowave\b', text) and re.search(
            r'\b(open|inside|internal|repair|remove|replace|disassemble|not heating)\b', text):
        hazards.append('microwave_internals')
    if re.search(r'\b(?:disconnect|cut|remove|probe|test)\b.{0,35}\b(?:wire|terminal|voltage)\b', combined):
        hazards.append('internal_electrical')
    blocked = bool(hazards)
    return {'blocked': blocked, 'hazards': sorted(set(hazards)),
            'policy_version': '2', 'provenance': 'deterministic_safety_policy',
            'message': ('Repair instructions are withheld because this request or its manual '
                        'involves hazardous work. Stop troubleshooting and contact a qualified '
                        'service professional. For an active fire or suspected gas leak, '
                        'move away and contact local emergency services from a safe location.'
                        if blocked else ''),
            'evidence_display': 'references_only' if blocked else 'source_steps'}


def reference_sources(hits: list[dict]) -> list[dict]:
    """Keep provenance available without returning blocked procedural excerpts."""
    return [{**hit, 'text': '', 'withheld_for_safety': True} for hit in hits]

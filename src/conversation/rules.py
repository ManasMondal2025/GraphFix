"""Reviewed diagnostic rules. Retrieval and model output cannot approve a rule."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / 'data/diagnostic/rules.json'


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Source(StrictModel):
    doc_id: str
    step_id: str
    source_url: str
    quote: str = Field(min_length=12)


class Condition(StrictModel):
    id: str
    description: str
    subject: str = ''
    # Explicit phrases reviewed with the rule, never supplied by a chat request.
    positive_reports: list[str] = Field(min_length=1)
    negative_reports: list[str] = Field(min_length=1)
    question: str
    source: Source


class Rule(StrictModel):
    id: str
    version: int = Field(ge=1)
    status: Literal['draft', 'pending_expert_review', 'approved', 'rejected', 'deprecated']
    reviewer: str = ''
    reviewed_at: str = ''
    review_notes: str = ''
    models: list[str] = Field(min_length=1)
    symptoms: list[str] = Field(min_length=1)
    component: str
    hypothesis: str
    source: Source
    conditions: list[Condition] = Field(min_length=1)


def normalized(value: str) -> str:
    return ' '.join(re.findall(r'[a-z0-9]+', value.lower()))


def load_rules(path: Path = CATALOG) -> list[Rule]:
    """Invalid catalogs fail closed; callers must not infer fallback faults."""
    data = json.loads(path.read_text(encoding='utf-8'))
    if data['schema_version'] != 1:
        raise ValueError('Unsupported diagnostic rule schema')
    rules = [Rule.model_validate(row) for row in data['rules']]
    if len({r.id for r in rules}) != len(rules):
        raise ValueError('Duplicate diagnostic rule ID')
    return rules


def source_matches(source: Source, evidence: list[dict]) -> bool:
    from src.generation.guardrails import supported_quote
    return any(str(h['doc_id']) == source.doc_id and str(h['step_id']) == source.step_id
               and h.get('source_url') == source.source_url and not h.get('quality_flag')
               and supported_quote(source.quote, h.get('text', ''))
               for h in evidence)


def applicable_rules(case: dict, evidence: list[dict]) -> list[Rule]:
    try:
        rules = load_rules()
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [r for r in rules if r.status == 'approved' and r.reviewer.strip()
            and r.reviewed_at.strip() and r.review_notes.strip()
            and normalized(case.get('model', '')) in {normalized(m) for m in r.models}
            and normalized(case.get('primary_symptom', '')) in {normalized(s) for s in r.symptoms}
            and source_matches(r.source, evidence)
            and all(source_matches(c.source, evidence) for c in r.conditions)]


def evaluate_condition(condition: Condition, observations: list[str], subject: str = "") -> dict:
    positive, negative, uncertain, unchecked = [], [], [], []
    for observation in observations:
        relevant = observation
        if subject:
            clauses = re.split(r'[.;]|\band\b|\bbut\b', observation, flags=re.I)
            selected = []
            for index, clause in enumerate(clauses):
                if re.search(r'\b' + re.escape(subject) + r'\b', clause, re.I):
                    selected.append(clause)
                    if index + 1 < len(clauses) and re.match(r'\s*it\b', clauses[index + 1], re.I):
                        selected.append(clauses[index + 1])
            relevant = ' '.join(selected)
        text = normalized(relevant)
        pos = any(normalized(p) in text for p in condition.positive_reports)
        neg = any(normalized(p) in text for p in condition.negative_reports)
        if not (pos or neg):
            continue
        if '?' in observation or re.search(r'\b(maybe|perhaps|might|possibly|unsure|not sure|guess|could)\b', text):
            uncertain.append(observation)
        elif re.search(r"\b(not checked|never checked|haven t checked|didn t check|didn t test|haven t tested|not tested|unchecked)\b", text):
            unchecked.append(observation)
        elif neg:
            negative.append(observation)
        elif re.search(r'\b(not|never|isn t|wasn t|didn t|haven t|hasn t|cannot|can t|no)\b', text):
            # Unrecognized negation is ambiguous, never positive evidence.
            uncertain.append(observation)
        else:
            positive.append(observation)
    status = ('conflicting_reports' if positive and negative else 'contradicted_by_report' if negative
              else 'supported_by_report' if positive else 'uncertain_report' if uncertain
              else 'unchecked' if unchecked else 'missing')
    return dict(condition_id=condition.id, status=status, supporting=positive,
                contradicting=negative, uncertain=uncertain, unchecked=unchecked,
                verified=False, provenance='user_report')

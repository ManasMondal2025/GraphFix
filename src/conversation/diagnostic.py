"""Validated per-case graphs. Never writes to the shared knowledge graph."""
from __future__ import annotations

import hashlib
import re
import csv
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from src.conversation.rules import applicable_rules, evaluate_condition
from src.generation.safety import assess_safety

@lru_cache(maxsize=1)
def component_vocabulary() -> tuple[str, ...]:
    """Read the existing extracted vocabulary; no appliance answers are preset."""
    path = Path(__file__).resolve().parents[2] / 'data/graph_dataset/nodes.csv'
    with path.open(encoding='utf-8', newline='') as stream:
        names = {row['normalized_name'].strip() for row in csv.DictReader(stream)
                 if row['entity_type'] in {'PART', 'COMPONENT'} and row['normalized_name'].strip()}
    return tuple(sorted(names, key=lambda name: (-len(name), name)))
CATEGORIES = {
    'washing machine': r'\b(washing machine|washer)\b',
    'refrigerator': r'\b(refrigerator|fridge)\b',
    'dishwasher': r'\bdishwasher\b', 'microwave': r'\bmicrowave\b',
    'oven': r'\b(oven|stove)\b', 'dryer': r'\bdryer\b',
    'air conditioner': r'\b(air conditioner|ac unit)\b',
    'vacuum': r'\b(vacuum|roomba)\b', 'coffee maker': r'\b(coffee maker|keurig)\b',
}


class Node(BaseModel):
    id: str
    type: Literal['Appliance', 'Model', 'Symptom', 'Observation', 'DiagnosticTest',
                  'TestResult', 'FaultHypothesis', 'Component', 'ManualEvidence',
                  'RepairStep', 'Brand', 'SafetyConstraint', 'PendingQuestion',
                  'DiagnosticRule', 'SuggestedCheck']
    label: str
    provenance: str
    status: str = 'recorded'
    data: dict = Field(default_factory=dict)


class Edge(BaseModel):
    source: str
    target: str
    type: str
    provenance: str


class CaseGraph(BaseModel):
    case_id: str
    version: int = 1
    state: str = 'intake'
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    next_question: str | None = None
    diagnosis_confirmed: Literal[False] = False

    @model_validator(mode='after')
    def valid_links(self):
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes) or any(e.source not in ids or e.target not in ids for e in self.edges):
            raise ValueError('Duplicate node or dangling graph edge')
        if any(not n.id.startswith(self.case_id + ':') for n in self.nodes):
            raise ValueError('Node belongs to another case')
        return self


def categories(text: str) -> set[str]:
    return {name for name, pattern in CATEGORIES.items() if re.search(pattern, text, re.I)}


def switching(question: str, case: dict) -> str:
    """Only an explicit switch or a clearly owned different problem opens a case."""
    if re.search(r'\b(start|begin) (a )?new (case|problem|diagnosis)\b', question, re.I):
        return 'new'
    if re.search(r'\b(new|another|different|separate) (problem|issue|appliance|case)\b', question, re.I):
        if re.match(r'\s*(could|might|is|would|does)\b', question, re.I):
            return 'clarify'
        return 'new'
    previous = categories(' '.join(str(case.get(k) or '') for k in ('appliance', 'model', 'primary_symptom')))
    current = categories(question)
    if previous and current - previous:
        if len(current) == 1 and re.search(r'\bmy\b', question, re.I) and re.search(
                r"\b(not|won't|doesn't|broken|leak\w*|problem|stopped)\b", question, re.I):
            return 'new'
        return 'clarify'
    return 'same'


def reported_observation(question: str) -> str | None:
    if '?' not in question and re.search(
            r'\b(I (?:checked|tested|noticed|observed|found|inspected|rechecked)|looks? (?:fine|intact|broken|clean|dusty)|'
            r'is (?:broken|intact|clogged|damaged|dusty|clean)|still (?:not|does)|result|reads?)\b', question, re.I):
        return question
    return None


CONDITION_REPORT = re.compile(
    r"\b(is|was|looks?|appears?|seems?)\s+(not\s+)?(damaged|broken|intact|undamaged)\b", re.I)
EXPLICIT_CORRECTION = re.compile(r"\b(actually|I was mistaken|I was wrong|I misspoke|correction)\b", re.I)


def _reported_condition(observation: str, previous_subject: str | None):
    """Compare physical condition reports only. Dust and damage are different properties."""
    if re.search(r"\b(maybe|might|possibly|not sure|unsure|could|never said|did not say|if)\b|\?", observation, re.I):
        return None
    reports = list(CONDITION_REPORT.finditer(observation))
    if len(reports) != 1:
        return None
    report = reports[0]
    names = [name for name in component_vocabulary()
             if re.search(r'\b' + re.escape(name) + r'\b', observation[:report.start()], re.I)]
    names = [name for name in names if not any(name != other and
             re.search(r'\b' + re.escape(name) + r'\b', other) for other in names)]
    subject = names[0] if len(names) == 1 else None
    if not names and re.search(r'\bit\s*$', observation[:report.start()], re.I):
        subject = previous_subject
    if not subject:
        return None
    if report[2] and report[3].lower() == 'broken':
        return None  # A component can be damaged without being broken.
    damage = report[3].lower() in {'damaged', 'broken'}
    return subject, damage != bool(report[2])


def update_graph(case: dict, evidence: list[dict], intake: dict, safety: dict,
                 answer_status: str = '', *, suggested_question: str | None = None,
                 answered_questions=(), new_observations=(), reported_at=None,
                 general_guidance: dict | None = None) -> dict:
    case_id = case['case_id']
    prior = case.get('graph_state') or {}
    nodes = {n['id']: deepcopy(n) for n in prior.get('nodes', [])}
    edges = {(e['source'], e['type'], e['target']): e for e in prior.get('edges', [])}

    def add(kind, label, provenance, *, key=None, status='recorded', **data):
        nid = case_id + ':' + kind + ':' + hashlib.sha256((key or label).encode()).hexdigest()[:16]
        nodes[nid] = {'id': nid, 'type': kind, 'label': label, 'provenance': provenance,
                      'status': status, 'data': data}
        return nid

    def link(src, kind, dst, provenance):
        edges[src, kind, dst] = {'source': src, 'target': dst, 'type': kind, 'provenance': provenance}

    appliance = add('Appliance', case.get('appliance') or 'Unidentified appliance', 'user_case', key='appliance')
    if case.get('brand'):
        link(appliance, 'HAS_BRAND', add('Brand', case['brand'], 'user_case'), 'user_case')
    if case.get('model'):
        link(appliance, 'HAS_MODEL', add('Model', case['model'], 'user_case'), 'user_case')
    if case.get('primary_symptom'):
        link(appliance, 'HAS_SYMPTOM', add('Symptom', case['primary_symptom'], 'user_report'), 'user_report')
    # Candidates require compatible retrieved knowledge; a replacement title is
    # only evidence that a component exists, never evidence of failure.
    compatible = intake.get('status') == 'ready'
    selected_doc = evidence[0]['doc_id'] if evidence else None
    allowed_docs = set(intake.get('allowed_doc_ids') or ([selected_doc] if selected_doc else []))
    for hit in evidence:
        hit_compatible = compatible and str(hit['doc_id']) in {str(d) for d in allowed_docs}
        manual = add('ManualEvidence', hit['title'], 'retrieved_manual', key=str(hit['doc_id']),
                     doc_id=hit['doc_id'], source_url=hit['source_url'], compatible=hit_compatible)
        link(appliance, 'DOCUMENTED_BY', manual, 'retrieval')
        step = add('RepairStep', f"Step {hit['order']}", 'retrieved_manual',
                   key=f"{hit['doc_id']}:{hit['step_id']}", doc_id=hit['doc_id'],
                   step_id=hit['step_id'], order=hit['order'], source_url=hit['source_url'],
                   text='' if safety['blocked'] else hit.get('text', ''),
                   withheld_for_safety=safety['blocked'], quality_flag=hit.get('quality_flag'))
        link(manual, 'HAS_REPAIR_STEP', step, 'retrieved_manual')
        if hit_compatible and not hit.get('quality_flag'):
            for component in component_vocabulary():
                if re.search(r'\b' + re.escape(component) + r's?\b', hit['title'], re.I):
                    comp = add('Component', component, 'retrieved_manual')
                    link(comp, 'DOCUMENTED_BY', manual, 'retrieved_manual')
    steps = [n for n in nodes.values() if n['type'] == 'RepairStep']
    by_order = {(n['data']['doc_id'], n['data']['order']): n for n in steps}
    for node in steps:
        following = by_order.get((node['data']['doc_id'], node['data']['order'] + 1))
        if following:
            link(node['id'], 'PRECEDES', following['id'], 'source_order')
    condition_reports = {}
    observation_ids = {}
    previous_subject = None
    unresolved_conflict = None
    for observation in case.get('observations', []):
        obs_key = case_id + ':Observation:' + hashlib.sha256(observation.encode()).hexdigest()[:16]
        previous_data = nodes.get(obs_key, {}).get('data', {})
        obs = add('Observation', observation, 'user_report', status='unverified', verified=False,
                  reported_at=previous_data.get('reported_at') or (reported_at if observation in new_observations else None))
        observation_ids[observation] = obs
        condition = _reported_condition(observation, previous_subject)
        if condition:
            subject, has_damage = condition
            previous_subject = subject
            older = condition_reports.setdefault(subject, [])
            nodes[obs]['data'].update(subject=subject, reported_damage=has_damage)
            for old_id, old_damage in older:
                if old_damage == has_damage or nodes[old_id]['status'] == 'superseded':
                    continue
                if EXPLICIT_CORRECTION.search(observation):
                    nodes[old_id]['status'] = 'superseded'
                    link(obs, 'SUPERSEDES_OBSERVATION', old_id, 'explicit_user_correction')
                else:
                    nodes[old_id]['status'] = nodes[obs]['status'] = 'conflicting_user_reports'
                    link(obs, 'CONTRADICTS_OBSERVATION', old_id, 'reported_condition_comparison')
            older.append((obs, has_damage))
        else:
            previous_subject = None
        link(appliance, 'HAS_OBSERVATION', obs, 'user_report')
        if re.search(r'\b(checked|tested|inspected|measured)\b', observation, re.I) and not re.search(
                r"\b(not|never|haven't|didn't)\b.{0,15}\b(checked|tested|inspected|measured)\b", observation, re.I):
            for component in component_vocabulary():
                if not re.search(r'\b' + re.escape(component) + r'\b', observation, re.I):
                    continue
                test = add('DiagnosticTest', f'User-reported {component} check', 'user_report',
                           key=component + observation, status='reported_complete', expected_result=None,
                           limitation='Recorded activity; not a prescribed or validated test.')
                result = add('TestResult', observation, 'user_report', status='unverified')
                link(test, 'PRODUCES_RESULT', result, 'user_report')
                comp = next((n['id'] for n in nodes.values() if n['type'] == 'Component' and n['label'] == component), None)
                if comp is None:
                    comp = add('Component', component, 'user_report')
                link(test, 'TESTS_COMPONENT', comp, 'user_report')
    # Preserve legacy candidates for audit, but never treat them as active faults.
    for node in nodes.values():
        if node['type'] == 'FaultHypothesis':
            node['status'] = 'inactive_requires_rule_review'
    for subject, reports in condition_reports.items():
        active = {damage for node_id, damage in reports if nodes[node_id]['status'] != 'superseded'}
        if len(active) > 1:
            unresolved_conflict = subject
        else:
            for node_id, _ in reports:
                if nodes[node_id]['status'] == 'conflicting_user_reports':
                    nodes[node_id]['status'] = 'unverified'
    rule_case = {**case, 'observations': [o for o, node_id in observation_ids.items()
                                          if nodes[node_id]['status'] != 'superseded']}
    active_rules = applicable_rules(rule_case, evidence) if compatible and not safety['blocked'] else []
    pending = []
    for rule in active_rules:
        evaluations = [evaluate_condition(c, rule_case['observations'], c.subject or rule.component) for c in rule.conditions]
        for condition, result in zip(rule.conditions, evaluations):
            if result['status'] in {'missing', 'uncertain_report', 'unchecked', 'conflicting_reports'}:
                if not assess_safety(condition.question)['blocked']:
                    pending.append(condition.question)
        # A rule alone does not establish that this case has a fault.
        if not any(r['supporting'] or r['contradicting'] for r in evaluations):
            continue
        rule_node = add('DiagnosticRule', rule.id, 'reviewed_rule_catalog', key=f'{rule.id}:{rule.version}',
                        status=rule.status, rule=rule.model_dump())
        supported = [o for r in evaluations for o in r['supporting']]
        contradicted = [o for r in evaluations for o in r['contradicting']]
        missing = [r['condition_id'] for r in evaluations if r['status'] != 'supported_by_report']
        status = ('conflicting_reports' if supported and contradicted else 'contradicted_by_report'
                  if contradicted else 'supported_by_report' if not missing else 'incomplete_evidence')
        hypothesis = add('FaultHypothesis', rule.hypothesis, 'reviewed_rule_catalog', key=rule.id,
                         status=status, component=rule.component, applicable_rules=[rule.id],
                         rule_version=rule.version, reviewer=rule.reviewer, review_status=rule.status,
                         supporting_evidence=[], contradicting_evidence=[], missing_evidence=missing,
                         condition_results=evaluations, requires_expert_validation=True,
                         limitation='Reviewed rule applied to unverified user reports; no fault is confirmed.')
        link(hypothesis, 'EVALUATED_BY', rule_node, 'reviewed_rule_catalog')
        for manual in list(nodes.values()):
            if manual['type'] == 'ManualEvidence' and str(manual['data'].get('doc_id')) == rule.source.doc_id:
                link(hypothesis, 'DOCUMENTED_BY', manual['id'], 'reviewed_rule_catalog')
        comp = add('Component', rule.component, 'reviewed_rule_catalog')
        link(hypothesis, 'AFFECTS_COMPONENT', comp, 'reviewed_rule_catalog')
        for report, relation, field in ([(o, 'SUPPORTS_HYPOTHESIS', 'supporting_evidence') for o in supported]
                                       + [(o, 'CONTRADICTS_HYPOTHESIS', 'contradicting_evidence') for o in contradicted]):
            obs = observation_ids[report]
            link(obs, relation, hypothesis, 'reviewed_rule_on_unverified_report')
            nodes[hypothesis]['data'][field].append(obs)
    if safety['blocked']:
        state, question = 'professional_assistance_recommended', None
        constraint = add('SafetyConstraint', safety['message'], safety['provenance'], hazards=safety['hazards'])
        link(appliance, 'REQUIRES_PRECAUTION', constraint, safety['provenance'])
        # A later hazardous turn also suppresses earlier procedural graph text.
        for node in nodes.values():
            if node['type'] == 'RepairStep':
                node['data']['text'] = ''
                node['data']['withheld_for_safety'] = True
    elif answer_status == 'unverified_ai_guidance' and general_guidance:
        for idx, step in enumerate(general_guidance.get('general_guidance_steps') or []):
            text = (step.get('instruction') or '').strip()
            if not text:
                continue
            check_id = add(
                'SuggestedCheck',
                text,
                'llm_unverified_general_guidance',
                key=f'ai:{idx}:{text}',
                status='unverified',
                limitation='General AI troubleshooting check; not verified against a catalog manual.',
            )
            link(appliance, 'UNVERIFIED_AI_CHECK', check_id, 'llm_unverified_general_guidance')
        for comp_name in general_guidance.get('suggested_components') or []:
            clean_comp = str(comp_name).strip().lower()
            if not clean_comp:
                continue
            existing_comp = next(
                (n['id'] for n in nodes.values() if n['type'] == 'Component' and n['label'].lower() == clean_comp),
                None,
            )
            if existing_comp is None:
                existing_comp = add(
                    'Component',
                    clean_comp,
                    'llm_unverified_general_guidance',
                    status='unverified',
                    limitation='Mentioned in unverified general AI guidance; no catalog manual matched.',
                )
            link(appliance, 'MENTIONS_COMPONENT', existing_comp, 'llm_unverified_general_guidance')
        state = 'unverified_general_guidance'
        if suggested_question and not assess_safety(suggested_question)['blocked']:
            question = suggested_question.strip()
        elif not case.get('model'):
            question = 'If you find the brand/model label later, enter it to check for an exact catalog manual.'
        else:
            question = None
    elif not case.get('appliance'):
        state, question = 'needs_appliance_identification', 'What type of appliance is this?'
    elif not case.get('model') or intake.get('status') == 'needs_details':
        state, question = 'needs_model_identification', 'What exact brand and model are printed on the product label?'
    elif not case.get('primary_symptom'):
        state, question = 'needs_symptom_clarification', 'What happens when you normally use the appliance?'
    else:
        state = 'repair_guidance_available' if answer_status == 'generated' else 'diagnosis_uncertain'
        if unresolved_conflict:
            question = f'You reported both damage and an intact {unresolved_conflict}. Which description reflects what you already observed?'
        elif suggested_question and not assess_safety(suggested_question)['blocked']:
            question = suggested_question.strip()
        elif pending:
            question = pending[0]
        elif not case.get('observations') and suggested_question is None:
            question = 'What visible error code or behavior have you already noticed?'
        else:
            question = None

    question_nodes = [node for node in nodes.values() if node['type'] == 'PendingQuestion']
    current = None
    resolved = set(answered_questions)
    for node in question_nodes:
        if node['status'] == 'answered_or_superseded':
            node['status'] = 'historical'
        if node['status'] != 'pending':
            continue
        label = node['label']
        identity_answered = (
            (label == 'What exact brand and model are printed on the product label?' and intake.get('status') == 'ready')
            or (label == 'What type of appliance is this?' and case.get('appliance'))
            or (label == 'What happens when you normally use the appliance?' and case.get('primary_symptom'))
            or (label == 'What visible error code or behavior have you already noticed?' and new_observations)
        )
        if label in resolved or identity_answered:
            node['status'] = 'answered'
        elif label == question and current is None:
            current = node['id']
        else:
            node['status'] = 'superseded'
    for key in list(edges):
        if key[1] == 'NEEDS_CLARIFICATION' and key[2] != current:
            edge = edges.pop(key)
            link(edge['source'], 'ASKED_CLARIFICATION', edge['target'], edge['provenance'])
    if question and question not in resolved and not current:
        qid = add('PendingQuestion', question, 'question_selection', key=f'{len(question_nodes)}:{question}',
                  status='pending', asked_at=reported_at)
        link(appliance, 'NEEDS_CLARIFICATION', qid, 'question_selection')
    elif question in resolved:
        question = None
    return CaseGraph(case_id=case_id, state=state, nodes=list(nodes.values()),
                     edges=list(edges.values()), next_question=question).model_dump()

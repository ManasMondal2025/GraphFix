"""GraphFix API: read-only retrieval with persistent isolated diagnostic cases."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from threading import RLock
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from neo4j.exceptions import Neo4jError
from pydantic import BaseModel, Field, ConfigDict

from src.generation.answer import (
    AnswerGenerationError,
    _completion,
    _completion_with_meta,
    deterministic_fallback_answer,
    generate_answer,
    generate_conversational_answer,
    generate_general_ai_guidance,
)
from src.generation.guardrails import assess_intake, model_compatibility, suspected_model_conflict
from src.generation.scope import choose_manual
from src.generation.provider import ProviderError, llm_provider, provider_config, public_error
from src.generation.safety import assess_safety, reference_sources
from src.retrieval.hybrid import HybridRetriever, Neo4jGraph, ROOT
from src.retrieval.local_graph import LocalGraph
from src.app.identification import (
    extract_model_from_text,
    identify_models,
    needs_identification,
    resolve_catalog_model,
)
from src.conversation.store import ConversationStore
from src.conversation.nlu import TurnUnderstanding, should_skip_llm_nlu, understand_turn
from src.conversation.diagnostic import CaseGraph, categories, switching, reported_observation, update_graph


STATIC = Path(__file__).parent / 'static'
app = FastAPI(title='GraphFix', version='0.3.0')
conversation_store = ConversationStore()
# Serialize turns for a session in this single-process localhost application.
# Fixed stripes bound lock memory; SQLite transactions protect individual writes.
SESSION_LOCKS = [RLock() for _ in range(64)]

class RequestModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class AssistRequest(RequestModel):
    question: str = Field(min_length=3, max_length=500)
    model: str | None = Field(default=None, max_length=120)
    symptom: str | None = Field(default=None, max_length=500)
    observed_test: str | None = Field(default=None, max_length=500)
    mode: Literal["vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"] = "tiered_hybrid"
    limit: int = Field(default=8, ge=1, le=10)
    generate: bool = True
    provider: Literal["auto", "gemini", "groq", "disabled"] | None = None


class SessionRequest(RequestModel):
    draft: bool = False
    brand: str | None = Field(default=None, max_length=80)
    appliance: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    symptom: str | None = Field(default=None, max_length=500)


class ChatRequest(RequestModel):
    brand: str | None = Field(default=None, max_length=80)
    session_id: str = Field(min_length=8, max_length=80)
    question: str = Field(min_length=3, max_length=500)
    appliance: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    symptom: str | None = Field(default=None, max_length=500)
    observed_test: str | None = Field(default=None, max_length=500)
    mode: Literal["vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"] = "tiered_hybrid"
    limit: int = Field(default=8, ge=1, le=10)
    provider: Literal["auto", "gemini", "groq", "disabled"] | None = None
    allow_general_guidance: bool = False


class NewCaseRequest(RequestModel):
    brand: str | None = Field(default=None, max_length=80)
    session_id: str = Field(min_length=8, max_length=80)
    appliance: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    symptom: str | None = Field(default=None, max_length=500)


class RestoreCaseRequest(RequestModel):
    session_id: str = Field(min_length=8, max_length=80)
    case_id: str = Field(min_length=8, max_length=80)


class SessionResponse(BaseModel):
    session_id: str
    active_case_id: str | None
    active_case: dict | None
    cases: list[dict]
    messages: list[dict]


class AssistanceResponse(BaseModel):
    model_config = ConfigDict(extra='allow')
    question: str
    mode: str
    graph_source: str
    answer_status: str
    answer_error: str | None = None
    answer: dict | None = None
    sources: list[dict]
    intake: dict
    safety: dict
    model_identification: dict | None = None


def graph_source() -> str:
    source = os.environ.get('GRAPH_SOURCE') or ('neo4j' if os.environ.get('NEO4J_PASSWORD') else 'csv')
    if source not in {'csv', 'neo4j'}:
        raise ValueError('GRAPH_SOURCE must be csv or neo4j')
    return source


@lru_cache(maxsize=1)
def get_retriever() -> HybridRetriever:
    return HybridRetriever(graph=Neo4jGraph.from_environment() if graph_source() == 'neo4j' else LocalGraph())


def _session_or_404(session_id: str) -> dict:
    state = conversation_store.get_session(session_id)
    if state is None:
        raise HTTPException(404, 'Conversation session not found')
    return state


def _case_or_404(session_id: str, case_id: str) -> dict:
    state = _session_or_404(session_id)
    case = next((c for c in state['cases'] if c['case_id'] == case_id), None)
    if case is None:
        raise HTTPException(404, 'Case not found in this session')
    return case


def _initialize_graph(state: dict) -> dict:
    case = state['active_case']
    if case is None:
        return state
    if not case['graph_state']:
        graph = update_graph(case, [], {}, assess_safety(''))
        conversation_store.update_case(case['case_id'], graph_state=graph)
    return _session_or_404(state['session_id'])


@app.exception_handler(sqlite3.Error)
async def database_error(_request, _exc):
    return JSONResponse(status_code=503, content={'detail': 'Conversation storage is temporarily unavailable. Retry later.'})


@app.post('/api/session', response_model=SessionResponse)
def create_session(request: SessionRequest):
    return _initialize_graph(conversation_store.create_session(
        appliance=request.appliance, brand=request.brand, model=request.model, symptom=request.symptom,
        draft=request.draft))


@app.get('/api/session/{session_id}', response_model=SessionResponse)
def read_session(session_id: str):
    with SESSION_LOCKS[hash(session_id) % len(SESSION_LOCKS)]:
        return _initialize_graph(_session_or_404(session_id))


@app.post('/api/case/new', response_model=SessionResponse)
def create_case(request: NewCaseRequest):
    with SESSION_LOCKS[hash(request.session_id) % len(SESSION_LOCKS)]:
        _session_or_404(request.session_id)
        return _initialize_graph(conversation_store.start_case(request.session_id,
            appliance=request.appliance, brand=request.brand, model=request.model, symptom=request.symptom,
            draft=not any((request.appliance, request.brand, request.model, request.symptom))))


@app.post('/api/case/restore', response_model=SessionResponse)
def restore_case(request: RestoreCaseRequest):
    with SESSION_LOCKS[hash(request.session_id) % len(SESSION_LOCKS)]:
        _case_or_404(request.session_id, request.case_id)
        return _initialize_graph(conversation_store.restore_case(request.session_id, request.case_id))


@app.get('/api/session/{session_id}/case/{case_id}/graph', response_model=CaseGraph)
def case_graph(session_id: str, case_id: str):
    case = _case_or_404(session_id, case_id)
    if not case['graph_state']:
        graph = update_graph(case, [], {}, assess_safety(''))
        conversation_store.update_case(case_id, graph_state=graph)
        return graph
    return case['graph_state']


def _run_assistance(request: AssistRequest, query: str, history=None) -> dict:
    try:
        selected_graph_source = graph_source()
    except ValueError:
        raise HTTPException(503, 'Invalid graph configuration. Set GRAPH_SOURCE to csv or neo4j.') from None
    safety = assess_safety(' '.join(filter(None, (request.question, request.model, request.symptom, request.observed_test))))
    hits, expanded, identification = [], [], None
    intake = assess_intake(request.model, request.symptom, request.observed_test, None)
    answer, status, error = None, 'skipped', None
    try:
        retriever = get_retriever()
        hits = choose_manual(retriever.search(query, mode=request.mode, limit=request.limit,
                                   **({'model': request.model or ''} if request.mode.startswith('tiered_') else {})), request.question, request.model or '')
        expanded = retriever.answer_context(hits, expand_manual=True)
        intake = assess_intake(request.model, request.symptom, request.observed_test, hits[0] if hits else None)
        intake['compatibility'] = model_compatibility(request.model, hits[0] if hits else None, retriever.metadata)
        compatibility = intake['compatibility']
        if compatibility['status'] == 'verified_compatible_model' and intake['status'] == 'model_mismatch':
            intake.update(status='ready', message='Compatibility established by a reviewed source record.')
        elif compatibility['status'] not in {'exact_model_match', 'verified_compatible_model'} and intake['status'] == 'ready':
            intake.update(status='model_mismatch', message='No verified manual match for this model. Confirm the product label.')
        if not hits:
            intake.update(status='insufficient_evidence', message='No matching manual evidence was found. No repair procedure is available for this request.')
        if needs_identification(request.model, retriever.metadata):
            intake = {**intake, 'status': 'needs_details', 'message': 'Please identify the exact appliance brand and model before requesting repair steps.'}
        # A conflicting model explicitly named in this turn must not be hidden
        # by filtering retrieval to the sticky case model.
        question_tokens = set(re.findall(r'[a-z0-9]+', request.question.lower()))
        model_tokens = set(re.findall(r'[a-z0-9]+', (request.model or '').lower()))
        for label in {h['category'] for h in retriever.metadata.values()}:
            label_tokens = set(re.findall(r'[a-z0-9]+', label.lower()))
            codes = {t for t in label_tokens if any(c.isdigit() for c in t) and len(t) >= 2}
            if (model_tokens and codes and codes <= question_tokens and not codes <= model_tokens
                    and (label_tokens - codes) & question_tokens
                    and not (compatibility['verified_compatible'] and hits and
                             codes <= set(re.findall(r'[a-z0-9]+', hits[0]['category'].lower())))):
                intake.update(status='model_mismatch', message='Your question names a different catalog model. Clarify the appliance or start a new case.')
                break
        if intake['status'] != 'ready':
            identification = identify_models(request.model, retriever.metadata)
        safety = assess_safety(' '.join(filter(None, (request.question, request.model, request.symptom, request.observed_test))),
                               expanded if intake['status'] == 'ready' else [])
    except (ValueError, OSError, RuntimeError, Neo4jError):
        status, error = 'retrieval_unavailable', 'Manual retrieval is unavailable. Check the graph files, embedding model and server configuration.'
    if safety['blocked']:
        status, error = 'safety_blocked', safety['message']
    elif error:
        pass
    elif intake['status'] != 'ready':
        status, error = intake['status'], intake['message']
    elif request.generate:
        config = provider_config()
        if request.provider == 'disabled' or not config['configured']:
            status = 'unconfigured'
            error = 'AI-generated explanation is unavailable. Manual references remain available.'
        else:
            try:
                answer = generate_answer(request.question, expanded, provider=request.provider or config['provider'],
                                         intake=intake, conversation_context=history or [])
                status = answer.get('status', 'generated')
                seen = {h['graph_step_id'] for h in hits}
                hits += [h for h in expanded if h['graph_step_id'] not in seen]
            except (AnswerGenerationError, ProviderError, httpx.HTTPError) as exc:
                status, error = public_error(exc)
    if safety['blocked']:
        hits = reference_sources(hits)
    elif intake['status'] != 'ready':
        hits = [{**h, 'text': '', 'withheld_pending_identification': True} for h in hits]
    else:
        # A nonselected related manual is not permission to display dangerous
        # instructions outside the selected procedure's hazard assessment.
        hits = [reference_sources([h])[0] if assess_safety('', [h])['blocked'] else h for h in hits]
    return {'question': request.question, 'mode': request.mode, 'graph_source': selected_graph_source,
            'answer_status': status, 'answer_error': error, 'answer': answer, 'sources': hits,
            'intake': intake, 'model_identification': identification, 'safety': safety}


@app.post('/api/assist', response_model=AssistanceResponse)
def assist(request: AssistRequest):
    if not request.question.strip():
        raise HTTPException(422, 'Question must contain text')
    query = ' '.join(filter(None, (request.model, request.symptom, request.question)))
    return _run_assistance(request, query)


@app.post('/api/chat', response_model=AssistanceResponse)
def chat(request: ChatRequest):
    with SESSION_LOCKS[hash(request.session_id) % len(SESSION_LOCKS)]:
        return _chat(request)


def _conflicting_model_in_question(question: str, active_model: str, metadata: dict, compatibility: dict, hits: list[dict]) -> bool:
    question_tokens = set(re.findall(r'[a-z0-9]+', question.lower()))
    model_tokens = set(re.findall(r'[a-z0-9]+', (active_model or '').lower()))
    if not model_tokens:
        return False
    for label in {h['category'] for h in metadata.values()}:
        label_tokens = set(re.findall(r'[a-z0-9]+', label.lower()))
        codes = {t for t in label_tokens if any(c.isdigit() for c in t) and len(t) >= 2}
        if (codes and codes <= question_tokens and not codes <= model_tokens
                and (label_tokens - codes) & question_tokens
                and not (compatibility.get('verified_compatible') and hits and
                         codes <= set(re.findall(r'[a-z0-9]+', hits[0]['category'].lower())))):
            return True
    return False


def _chat(request: ChatRequest) -> dict:
    if not request.question.strip():
        raise HTTPException(422, 'Question must contain text')
    state = _session_or_404(request.session_id)
    case = state['active_case']
    form_model = request.model
    if request.brand and (not form_model or request.brand.casefold() not in form_model.casefold()):
        form_model = ' '.join(filter(None, (request.brand, form_model)))
    if case is None:
        state = conversation_store.start_case(request.session_id, appliance=request.appliance,
                                             brand=request.brand, model=form_model, symptom=request.symptom)
        case = state['active_case']
    history = conversation_store.recent_messages(case['case_id'], limit=8)

    # 1. Deterministic safety gate runs BEFORE any LLM call.
    initial_safety = assess_safety(' '.join(filter(None, (
        request.question, request.model, request.symptom, request.observed_test,
        case.get('model'), case.get('primary_symptom'), ' '.join(case.get('observations') or []),
    ))))
    if initial_safety['blocked']:
        reported_at = conversation_store.add_message(request.session_id, case['case_id'], 'user', request.question)
        new_reports = []
        if request.observed_test and request.observed_test not in case['observations']:
            conversation_store.update_case(case['case_id'], observation=request.observed_test)
            new_reports.append(request.observed_test)
            case = _session_or_404(request.session_id)['active_case']
        graph = update_graph(case, [], {}, initial_safety, 'safety_blocked',
                             new_observations=new_reports, reported_at=reported_at)
        assistant_text = initial_safety['message']
        payload = json.dumps({'text': assistant_text, 'answer_status': 'safety_blocked',
                              'safety': initial_safety, 'sources': [], 'next_question': graph['next_question']},
                             ensure_ascii=False)
        conversation_store.update_case(case['case_id'], graph_state=graph)
        conversation_store.add_message(request.session_id, case['case_id'], 'assistant', payload)
        refreshed = _session_or_404(request.session_id)
        return {'question': request.question, 'mode': request.mode, 'graph_source': graph_source(),
                'answer_status': 'safety_blocked', 'answer_error': assistant_text, 'answer': None,
                'sources': [], 'intake': {'status': 'safety_blocked'}, 'safety': initial_safety,
                'model_identification': None, 'session_id': request.session_id,
                'case_id': case['case_id'], 'case': refreshed['active_case'],
                'context_preserved': True, 'history': refreshed['messages'],
                'next_question': graph['next_question'], 'assistant_message': assistant_text}

    # 2. Natural Turn Understanding via LLM (skipped when structured inputs already suffice).
    config = provider_config()
    requested_provider = request.provider
    effective_configured = config['configured'] and requested_provider != 'disabled'
    if requested_provider in {'gemini', 'groq'}:
        from src.generation.provider import is_provider_configured
        effective_configured = is_provider_configured(requested_provider)
    nlu_meta: dict = {'provider': 'none', 'model': None, 'attempts': []}
    nlu_provider_failed = False
    skip_nlu = should_skip_llm_nlu(
        request.question, case, form_model=request.model, form_symptom=request.symptom,
    )

    def _nlu_complete(msgs: list[dict]) -> str:
        nonlocal nlu_provider_failed
        try:
            text, meta = _completion_with_meta(
                msgs,
                provider=requested_provider or config['provider'],
                response_schema=TurnUnderstanding,
                allow_fallback=(requested_provider in {None, 'auto', 'gemini'}),
            )
            nlu_meta.update(meta)
            return text
        except (ProviderError, httpx.HTTPError) as exc:
            nlu_provider_failed = True
            code, _ = public_error(exc)
            nlu_meta['attempts'].extend(getattr(exc, 'attempts', None) or
                                        [{'provider': requested_provider or config['provider'], 'status': code}])
            raise

    can_call_nlu = effective_configured and not skip_nlu
    turn = understand_turn(
        request.question,
        case,
        history,
        complete=_nlu_complete if can_call_nlu else None,
    )
    if skip_nlu and request.symptom and request.symptom.strip():
        turn.search_queries = list(dict.fromkeys([request.symptom.strip(), request.question.strip()]))[:3]
    grounded_switch = switching(request.question, case)
    if turn.case_action == 'new_case' and grounded_switch != 'new' and not any(
            value and value != case.get(key) for key, value in
            (('appliance', request.appliance), ('model', form_model))):
        turn.case_action = 'clarify_switch' if grounded_switch == 'clarify' else 'continue'
    if not any(case.get(k) for k in ('appliance', 'model', 'primary_symptom')) and turn.case_action in {'new_case', 'clarify_switch'}:
        turn.case_action = 'continue'

    if turn.case_action == 'clarify_switch':
        text = 'Is this a new appliance problem, or a comparison within the current case? Use New Case to switch.'
        conversation_store.add_message(request.session_id, case['case_id'], 'user', request.question)
        conversation_store.add_message(request.session_id, case['case_id'], 'assistant', text)
        refreshed = _session_or_404(request.session_id)
        return {'question': request.question, 'mode': request.mode, 'graph_source': graph_source(),
                'answer_status': 'needs_case_clarification', 'answer_error': text, 'answer': None,
                'sources': [], 'intake': {}, 'safety': initial_safety,
                'case': case, 'case_id': case['case_id'], 'session_id': request.session_id,
                'context_preserved': True, 'history': refreshed['messages']}

    if turn.case_action == 'out_of_scope':
        text = 'Please ask a home-appliance repair, maintenance, or troubleshooting question.'
        conversation_store.add_message(request.session_id, case['case_id'], 'user', request.question)
        conversation_store.add_message(request.session_id, case['case_id'], 'assistant', text)
        refreshed = _session_or_404(request.session_id)
        return {'question': request.question, 'mode': request.mode, 'graph_source': graph_source(),
                'answer_status': 'out_of_scope', 'answer_error': text, 'answer': None,
                'sources': [], 'intake': {'status': 'out_of_scope', 'message': text},
                'safety': initial_safety, 'model_identification': None,
                'session_id': request.session_id, 'case_id': case['case_id'],
                'case': refreshed['active_case'], 'context_preserved': True,
                'history': refreshed['messages'], 'next_question': None, 'assistant_message': text}

    if turn.case_action == 'new_case':
        # The browser sends edited fields only. Ignore unchanged echoes from older clients.
        prior_case = case
        fields = {'appliance': request.appliance, 'brand': request.brand, 'model': form_model,
                  'symptom': request.symptom}
        fields = {key: value for key, value in fields.items() if value and
                  value != prior_case.get('primary_symptom' if key == 'symptom' else key)}
        state = conversation_store.start_case(request.session_id, **fields)
        case = state['active_case']
        form_model = fields.get('model')
        history = []
        if turn.source == 'fallback' and not reported_observation(request.question):
            turn.new_observations = []

    # 3. Sticky case state updates from explicit fields, NLU, and catalog linking.
    updates = {}
    if not case.get('appliance'):
        appliance = ((request.appliance if turn.case_action != 'new_case' else None)
                     or turn.appliance_type)
        if not appliance:
            found_cats = categories(request.question) or categories(case.get('model') or form_model or '')
            appliance = next(iter(found_cats)) if len(found_cats) == 1 else None
        if appliance:
            updates['appliance'] = appliance
    if not case.get('brand') and (request.brand or turn.brand) and turn.case_action != 'new_case':
        updates['brand'] = request.brand or turn.brand

    form_changed = bool(form_model and form_model != (case.get('model') or '').strip())
    candidate_model = form_model if form_changed else (turn.model_mention.strip() if turn.model_mention else form_model)

    if not case.get('primary_symptom'):
        updates['symptom'] = (
            (request.symptom if turn.case_action != 'new_case' else None)
            or request.question
        )

    new_obs = []
    if request.observed_test:
        new_obs.append(request.observed_test.strip())
    for item in turn.new_observations:
        clean_obs = item.strip()
        if clean_obs and clean_obs not in new_obs:
            new_obs.append(clean_obs)
    existing_obs = set(case.get('observations') or [])
    new_obs = [o for o in new_obs if o not in existing_obs]

    # Save user turn BEFORE retrieval so failures never lose user input.
    reported_at = conversation_store.add_message(request.session_id, case['case_id'], 'user', request.question)

    # 4. Catalog identification & Multi-Tier GraphRAG retrieval.
    try:
        selected_graph_source = graph_source()
    except ValueError:
        raise HTTPException(503, 'Invalid graph configuration. Set GRAPH_SOURCE to csv or neo4j.') from None

    hits, expanded, identification = [], [], None
    answer, status, error = None, 'skipped', None
    safety = initial_safety
    intake = {'status': 'needs_details', 'message': 'Please identify your appliance brand and model.',
              'model': case.get('model') or candidate_model or '', 'symptom': case.get('primary_symptom') or '',
              'observed_test': '; '.join(case.get('observations') or []), 'diagnosis_confirmed': False}

    observations_saved = False
    try:
        retriever = get_retriever()
        if not case.get('model') and not candidate_model:
            extracted = extract_model_from_text(request.question, retriever.metadata)
            if extracted:
                candidate_model = extracted

        existing_resolved = (
            resolve_catalog_model(case.get('model'), updates.get('appliance') or case.get('appliance'), retriever.metadata)
            if case.get('model') else {'status': 'missing'}
        )
        if existing_resolved['status'] == 'exact':
            # Sticky identity once an exact catalog model is established.
            resolved = existing_resolved
            active_model_input = case.get('model')
            if active_model_input != resolved['matched_label']:
                updates['model'] = resolved['matched_label']
        else:
            active_model_input = candidate_model or case.get('model')
            resolved = resolve_catalog_model(
                active_model_input,
                updates.get('appliance') or case.get('appliance'),
                retriever.metadata,
            )
            if resolved['status'] != 'exact':
                extracted = extract_model_from_text(request.question, retriever.metadata)
                if extracted:
                    active_model_input = extracted
                    resolved = resolve_catalog_model(
                        extracted,
                        updates.get('appliance') or case.get('appliance'),
                        retriever.metadata,
                    )
            if resolved['status'] == 'exact':
                updates['model'] = resolved['matched_label']
            elif (not case.get('model') or existing_resolved['status'] != 'exact') and active_model_input and active_model_input != case.get('model'):
                updates['model'] = active_model_input

        if updates:
            conversation_store.update_case(case['case_id'], **updates)
        for obs in new_obs:
            conversation_store.update_case(case['case_id'], observation=obs)
        observations_saved = True
        case = _session_or_404(request.session_id)['active_case']

        active_model = case.get('model') or ''
        active_symptom = case.get('primary_symptom') or request.question
        obs_summary = '; '.join((case.get('observations') or [])[-3:])[:500]

        if resolved['status'] in {'missing', 'ambiguous'}:
            probe = active_model or case.get('appliance') or ''
            identification = identify_models(probe, retriever.metadata)
            if resolved['status'] == 'ambiguous' and resolved['candidates']:
                identification['candidates'] = [
                    c for c in identification['candidates']
                    if c['label'] in resolved['candidates']
                ] or identification['candidates']
                identification['candidate_count'] = len(identification['candidates'])
                identification['needs_brand'] = False
                identification['message'] = (
                    'Multiple catalog models match what you entered. Confirm the exact model on your product label before using repair steps.'
                )
            intake = {
                'status': 'needs_details',
                'message': identification['message'],
                'model': active_model,
                'symptom': active_symptom,
                'observed_test': obs_summary,
                'diagnosis_confirmed': False,
            }
            status, error = 'needs_details', identification['message']
        else:
            # Check explicit conflicting model in the user's question
            if _conflicting_model_in_question(request.question, active_model, retriever.metadata, {}, []):
                intake = {
                    'status': 'model_mismatch',
                    'message': 'Your question names a different catalog model. Clarify the appliance or start a new case.',
                    'model': active_model,
                    'symptom': active_symptom,
                    'observed_test': obs_summary,
                    'diagnosis_confirmed': False,
                }
                identification = identify_models(active_model, retriever.metadata)
                status, error = 'model_mismatch', intake['message']
            elif resolved['status'] == 'unsupported':
                # Check reviewed cross-model compatibility records before abstaining.
                compat_docs = set()
                from src.generation.compatibility import compatible_documents
                compat_docs = compatible_documents(active_model, retriever.metadata)
                if not compat_docs:
                    intake = {
                        'status': 'insufficient_evidence',
                        'message': f"No manual for '{active_model}' was found in the catalog. Confirm the exact model label or consult the manufacturer manual.",
                        'model': active_model,
                        'symptom': active_symptom,
                        'observed_test': obs_summary,
                        'diagnosis_confirmed': False,
                    }
                    identification = identify_models(active_model, retriever.metadata)
                    status, error = 'insufficient_evidence', intake['message']
                else:
                    resolved = {**resolved, 'status': 'verified_compatible', 'doc_ids': compat_docs}

            if (status == 'skipped' and new_obs and '?' not in request.question
                    and reported_observation(request.question) and turn.case_action == 'continue'
                    and not request.observed_test and not re.search(r'\b(how|what|should I|please)\b', request.question, re.I)
                    and resolved['status'] == 'exact' and history):
                # Reuse the last safe compatible evidence for report-only turns.
                last_sources = next((m['payload']['sources'] for m in reversed(state['messages'])
                                     if m.get('payload') and m['payload'].get('sources')
                                     and (m['payload'].get('intake') or {}).get('status') == 'ready'
                                     and not (m['payload'].get('safety') or {}).get('blocked')), [])
                allowed = {str(d) for d in resolved['doc_ids']}
                hits = [h for h in last_sources if str(h['doc_id']) in allowed and h.get('text')]
                intake.update(status='ready', message='', model=active_model, symptom=active_symptom,
                              allowed_doc_ids=sorted(allowed))
                status = 'observation_recorded'
            if status == 'skipped':
                search_query = ' '.join(filter(None, (
                    active_model, request.question, active_symptom,
                    ' '.join((case.get('observations') or [])[-4:])[:1000],
                )))[:4000]
                allowed_cats = resolved.get('categories') or None
                hits = retriever.search(
                    search_query,
                    mode=request.mode,
                    limit=request.limit,
                    **({'model': active_model} if request.mode.startswith('tiered_') else {}),
                    extra_queries=turn.search_queries,
                    allowed_categories=allowed_cats,
                )
                allowed_docs = {str(d) for d in resolved.get('doc_ids', [])}
                hits = [h for h in hits if str(h['doc_id']) in allowed_docs]
                hits = choose_manual(hits, request.question, active_model)
                max_manuals = 3 if request.mode.startswith('tiered_') else 1
                expanded = retriever.answer_context(hits, expand_manual=True, max_manuals=max_manuals)

                top_hit = hits[0] if hits else None
                if not hits:
                    intake = {
                        'status': 'insufficient_evidence',
                        'message': 'No matching manual evidence was found for this appliance and problem.',
                        'model': active_model,
                        'symptom': active_symptom,
                        'observed_test': obs_summary,
                        'diagnosis_confirmed': False,
                    }
                    status, error = 'insufficient_evidence', intake['message']
                elif suspected_model_conflict(top_hit['title'], top_hit['category']) and not model_compatibility(active_model, top_hit, retriever.metadata)['verified_compatible']:
                    intake = {
                        'status': 'model_review_required',
                        'message': 'The guide title and device category contain different model identifiers. Verify compatibility before using this procedure.',
                        'model': active_model,
                        'symptom': active_symptom,
                        'observed_test': obs_summary,
                        'diagnosis_confirmed': False,
                    }
                    status, error = 'model_review_required', intake['message']
                else:
                    compatibility = model_compatibility(active_model, top_hit, retriever.metadata)
                    intake = {
                        'status': 'ready',
                        'message': '',
                        'model': active_model,
                        'appliance': case.get('appliance') or '',
                        'symptom': active_symptom,
                        'observed_test': obs_summary,
                        'observations': case.get('observations') or [],
                        'answered_questions': turn.answered_questions,
                        'compatibility': compatibility,
                        'allowed_doc_ids': list(resolved.get('doc_ids') or []),
                        'diagnosis_confirmed': False,
                    }
                    # Screen each candidate manual separately so an unrelated hazardous
                    # secondary manual does not block a safe primary manual.
                    by_doc = {}
                    for item in expanded:
                        by_doc.setdefault(str(item['doc_id']), []).append(item)
                    primary_doc = str(top_hit['doc_id'])
                    safe_expanded = [
                        item for doc, items in by_doc.items()
                        if doc in allowed_docs and not assess_safety('', items)['blocked']
                        and not suspected_model_conflict(items[0]['title'], items[0]['category'])
                        for item in items
                    ]
                    user_plus_primary = (
                        by_doc.get(primary_doc, [])
                        if primary_doc in by_doc
                        else (safe_expanded or expanded)
                    )
                    safety = assess_safety(
                        ' '.join(filter(None, (request.question, active_model, active_symptom, obs_summary))),
                        user_plus_primary,
                    )
                    if not safety['blocked'] and safe_expanded:
                        expanded = safe_expanded
                        hits = [h for h in hits if not assess_safety('', [h])['blocked']] or hits
                    provider_used = 'none'
                    provider_model = None
                    provider_attempts = list(nlu_meta.get('attempts') or [])
                    if safety['blocked']:
                        status, error = 'safety_blocked', safety['message']
                    elif not effective_configured or nlu_provider_failed:
                        reason = (
                            'AI-generated explanation is unavailable because cloud LLM providers failed.'
                            if nlu_provider_failed
                            else 'AI-generated explanation is unavailable.'
                        )
                        fallback_status = 'deterministic_fallback' if nlu_provider_failed else 'unconfigured'
                        answer = deterministic_fallback_answer(
                            request.question,
                            expanded,
                            intake=intake,
                            status=fallback_status,
                            reason=reason,
                            provider_attempts=provider_attempts,
                        )
                        status = answer['status']
                        error = answer['evidence_summary']
                        hit_meta = {(str(h['doc_id']), str(h['step_id'])): h for h in hits}
                        hits = [
                            {
                                **hit_meta.get((str(src['doc_id']), str(src['step_id'])), {}),
                                **src,
                                'category': src.get('category') or top_hit['category'],
                                'retrieved_by': hit_meta.get((str(src['doc_id']), str(src['step_id'])), {}).get('retrieved_by') or ['manual_context'],
                            }
                            for src in (answer.get('sources') or expanded)
                        ]
                    else:
                        try:
                            answer = generate_conversational_answer(
                                request.question,
                                expanded,
                                provider=requested_provider or config['provider'],
                                allow_fallback=(requested_provider in {None, 'auto', 'gemini'}),
                                intake=intake,
                                conversation_context=history,
                            )
                            status = answer.get('status', 'generated')
                            if answer.get('safety', {}).get('blocked'):
                                safety = answer['safety']
                            provider_used = answer.get('provider_used') or 'none'
                            provider_model = answer.get('provider_model')
                            provider_attempts.extend(answer.get('provider_attempts') or [])
                            hit_meta = {(str(h['doc_id']), str(h['step_id'])): h for h in hits}
                            merged_sources = []
                            for src in answer.get('sources') or expanded:
                                base = hit_meta.get((str(src['doc_id']), str(src['step_id'])), {})
                                merged_sources.append({
                                    **base,
                                    **src,
                                    'category': src.get('category') or base.get('category') or top_hit['category'],
                                    'retrieved_by': src.get('retrieved_by') or base.get('retrieved_by') or ['manual_context'],
                                })
                            hits = merged_sources
                        except (ProviderError, httpx.HTTPError) as exc:
                            err_code, err_msg = public_error(exc)
                            provider_attempts.extend(getattr(exc, 'attempts', None) or
                                                     [{'provider': requested_provider or config['provider'], 'status': err_code}])
                            answer = deterministic_fallback_answer(
                                request.question,
                                expanded,
                                intake=intake,
                                status='deterministic_fallback',
                                reason='AI-generated explanation is unavailable.',
                                provider_attempts=provider_attempts,
                            )
                            status = answer['status']
                            error = f"{err_msg} {answer['evidence_summary']}"
                            hit_meta = {(str(h['doc_id']), str(h['step_id'])): h for h in hits}
                            hits = [
                                {
                                    **hit_meta.get((str(src['doc_id']), str(src['step_id'])), {}),
                                    **src,
                                    'category': src.get('category') or top_hit['category'],
                                    'retrieved_by': hit_meta.get((str(src['doc_id']), str(src['step_id'])), {}).get('retrieved_by') or ['manual_context'],
                                }
                                for src in (answer.get('sources') or expanded)
                            ]
                        except AnswerGenerationError as exc:
                            status, error = public_error(exc)

        # Out-of-dataset Option 2: explicitly badged, safety-gated unverified AI guidance.
        unknown_model_reply = bool(
            re.search(r"\b(?:don'?t|do not|no idea|not sure|unknown|skip)\b", request.question, re.I)
        )
        prior_needs_details = any(
            m.get('role') == 'assistant' and (m.get('payload') or {}).get('answer_status') == 'needs_details'
            for m in history
        )
        can_offer_general = (
            request.allow_general_guidance
            and effective_configured
            and not nlu_provider_failed
            and (
                status == 'insufficient_evidence'
                or (
                    status == 'needs_details'
                    and (resolved['status'] == 'missing' or unknown_model_reply or prior_needs_details)
                )
            )
        )
        if can_offer_general:
            pre_safety = assess_safety(
                ' '.join(filter(None, (request.question, case.get('appliance'), active_model, active_symptom, obs_summary))),
                [],
            )
            if pre_safety['blocked']:
                safety = pre_safety
                status, error = 'safety_blocked', safety['message']
            else:
                try:
                    intake_ctx = {
                        **intake,
                        'appliance': case.get('appliance') or '',
                        'model': active_model,
                        'symptom': active_symptom,
                        'observations': case.get('observations') or [],
                    }
                    answer = generate_general_ai_guidance(
                        request.question,
                        intake=intake_ctx,
                        conversation_context=history,
                        provider=requested_provider or config['provider'],
                        allow_fallback=(requested_provider in {None, 'auto', 'gemini'}),
                    )
                    provider_used = (answer or {}).get('provider_used') or 'none'
                    provider_model = (answer or {}).get('provider_model')
                    provider_attempts = list(nlu_meta.get('attempts') or []) + list((answer or {}).get('provider_attempts') or [])
                    if answer.get('status') == 'safety_blocked':
                        safety = answer.get('safety') or safety
                        status, error = 'safety_blocked', safety['message']
                        answer = None
                    else:
                        status, error = 'unverified_ai_guidance', None
                except (ProviderError, httpx.HTTPError, AnswerGenerationError) as exc:
                    err_code, err_msg = public_error(exc)
                    provider_attempts = list(nlu_meta.get('attempts') or []) + list(
                        getattr(exc, 'attempts', None)
                        or [{'provider': requested_provider or config['provider'], 'status': err_code}]
                    )
                    error = f'{error} ({err_msg})' if error else err_msg
    except (ValueError, OSError, RuntimeError, Neo4jError):
        if not observations_saved and candidate_model and not case.get('model'):
            updates.setdefault('model', candidate_model)
        if updates:
            conversation_store.update_case(case['case_id'], **updates)
        if not observations_saved:
            for obs in new_obs:
                conversation_store.update_case(case['case_id'], observation=obs)
        case = _session_or_404(request.session_id)['active_case']
        status, error = 'retrieval_unavailable', 'Manual retrieval is unavailable. Check the graph files, embedding model and server configuration.'
        provider_used, provider_model, provider_attempts = 'none', None, []

    if 'provider_used' not in locals():
        provider_used, provider_model = 'none', None
        provider_attempts = list(nlu_meta.get('attempts') or [])
    provider_stages = {
        'nlu': {**nlu_meta, 'status': 'generated' if turn.source == 'llm' else 'deterministic',
                'reason': 'structured_or_clear_turn' if skip_nlu else
                          'provider_unavailable_or_invalid_response' if can_call_nlu and turn.source != 'llm' else
                          'provider_disabled_or_unconfigured' if not can_call_nlu else None},
        'answer': {'provider': provider_used, 'model': provider_model, 'status': status,
                   'reason': error or (answer or {}).get('fallback_reason')},
    }

    if safety['blocked']:
        hits = reference_sources(hits)
    elif intake.get('status') != 'ready':
        hits = [{**h, 'text': '', 'withheld_pending_identification': True} for h in hits]
    else:
        hits = [reference_sources([h])[0] if assess_safety('', [h])['blocked'] or h.get('quality_flag') else h for h in hits]

    suggested_q = (
        answer.get('follow_up_question')
        if isinstance(answer, dict) and answer.get('answer_method') != 'deterministic_graphrag_fallback' and 'follow_up_question' in answer
        else None
    )
    graph = update_graph(case, hits, intake, safety, status, suggested_question=suggested_q,
                         answered_questions=turn.answered_questions, new_observations=new_obs,
                         reported_at=reported_at,
                         general_guidance=answer if status == 'unverified_ai_guidance' else None)
    assistant_text = (
        (answer.get('evidence_summary') or answer.get('uncertainty')) if answer else error
    ) or 'No supported diagnosis is available.'
    if status == 'observation_recorded':
        assistant_text = 'I recorded your observation. Root cause not established from the available documentation and observations.'
    prior_question = (case.get('graph_state') or {}).get('next_question')
    if graph['next_question'] and graph['next_question'] != prior_question:
        assistant_text += ' ' + graph['next_question']

    summary = json.dumps({
        'appliance': case.get('appliance'),
        'model': case.get('model'),
        'symptom': case.get('primary_symptom'),
        'observations': (case.get('observations') or [])[-6:],
        'state': graph['state'],
    }, ensure_ascii=False)[:3000]
    conversation_store.update_case(
        case['case_id'],
        graph_state=graph,
        summary=summary,
        fault_hypotheses=[n for n in graph['nodes'] if n['type'] == 'FaultHypothesis'
                          and n['status'] != 'inactive_requires_rule_review'],
    )
    stored_assistant = json.dumps({
        'payload_version': 1,
        'text': assistant_text,
        'answer': answer,
        'sources': hits,
        'intake': intake,
        'understanding': turn.model_dump(),
        'retrieval': {'mode': request.mode, 'search_concepts': turn.search_queries},
        'provider_used': provider_used,
        'provider_model': provider_model,
        'provider_attempts': provider_attempts,
        'provider_stages': provider_stages,
        'answer_status': status,
        'answer_error': error,
        'next_question': graph['next_question'],
        'safety': safety,
        'model_identification': identification,
    }, ensure_ascii=False)
    conversation_store.add_message(request.session_id, case['case_id'], 'assistant', stored_assistant)
    refreshed = _session_or_404(request.session_id)
    return {
        'question': request.question,
        'mode': request.mode,
        'graph_source': selected_graph_source,
        'answer_status': status,
        'answer_error': error,
        'answer': answer,
        'sources': hits,
        'intake': intake,
        'model_identification': identification,
        'safety': safety,
        'provider_used': provider_used,
        'provider_model': provider_model,
        'provider_attempts': provider_attempts,
        'session_id': request.session_id,
        'case_id': case['case_id'],
        'provider_stages': provider_stages,
        'case': refreshed['active_case'],
        'context_preserved': True,
        'history': refreshed['messages'],
        'next_question': graph['next_question'],
        'assistant_message': assistant_text,
        'understanding': turn.model_dump(),
        'retrieval': {'mode': request.mode, 'search_concepts': turn.search_queries},
    }


@app.get('/')
def home():
    return FileResponse(STATIC / 'index.html')


@app.get('/app.css')
def css():
    return FileResponse(STATIC / 'app.css', media_type='text/css')


@app.get('/app.js')
def javascript():
    return FileResponse(STATIC / 'app.js', media_type='text/javascript')


@app.get('/api/health')
def health():
    config = provider_config()
    try:
        source = graph_source()
    except ValueError:
        source = 'invalid_configuration'
    return {'status': 'configured' if config['configured'] else 'configuration_needed',
            'graph_source': source, 'llm_configured': config['configured'],
            'llm_provider': config['provider'], 'llm_model': config['model'],
            'fallback_provider': config.get('fallback_provider'),
            'fallback_configured': config.get('fallback_configured', False),
            'llm_error': config['error'], 'llm_service_verified': False,
            'index_available': (ROOT / 'data/vector_dataset/index.faiss').exists()}

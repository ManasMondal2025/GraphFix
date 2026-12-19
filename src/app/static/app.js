const form = document.querySelector('#question-form');
const message = document.querySelector('#message');
const answerSection = document.querySelector('#answer-section');
const sourcesSection = document.querySelector('#sources-section');
const answerBox = document.querySelector('#answer');
const sourcesBox = document.querySelector('#sources');
const button = document.querySelector('#submit');
const status = document.querySelector('#system-status');
const newCaseButton = document.querySelector('#new-case');
const caseStatus = document.querySelector('#case-status');
let sessionId = localStorage.getItem('graphfix_session_id');
const identificationSection = document.querySelector('#identification-section');
const identificationBox = document.querySelector('#identification');

function renderIdentification(info) {
  identificationBox.replaceChildren(element('p', info.message), element('p', info.follow_up));
  if (info.needs_brand) {
    identificationBox.append(element('p', 'Enter the brand and appliance type above, even if you do not know the model.'));
  }
  for (const candidate of info.candidates) {
    const card = element('article', undefined, 'source');
    card.append(element('h3', candidate.label));
    card.append(element('p', `${candidate.manual_count} guides in the catalog. ${candidate.example_manual}`));
    if (candidate.has_model_code || candidate.identifiable) {
      const confirm = element('button', 'This model matches my product label');
      confirm.type = 'button';
      confirm.addEventListener('click', () => {
        document.querySelector('#model').value = candidate.label;
        document.querySelector('#question').focus();
        message.textContent = 'Model filled in. Describe the symptom and press Search manuals to continue.';
      });
      card.append(confirm);
    } else {
      card.append(element('p', 'This source has a generic device label; it does not confirm a specific model.'));
    }
    identificationBox.append(card);
  }
  if (!info.candidates.length && !info.needs_brand) {
    identificationBox.append(element('p', 'No candidate models match that description. Check the product label or provide a matching manual.'));
  }
  identificationSection.classList.remove('hidden');
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function citationNodes(refs, sources = []) {
  return (refs || []).map(ref => {
    const source = sources.find(item => item.id === ref);
    if (!source) return element('span', ref, 'citation');
    const link = element('a', ref, 'citation');
    link.href = safeURL(source.source_url);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.title = `${source.title}, step ${source.order}`;
    return link;
  });
}

function renderAnswer(answer) {
  answerBox.replaceChildren();
  const manualWarnings = (answer.sources || []).filter(source => /\b(DANGER|WARNING)\b/i.test(source.text));
  if (manualWarnings.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Manual safety warning'));
    manualWarnings.slice(0, 2).forEach(source => {
      const paragraph = element('p', source.text + ' ');
      paragraph.append(...citationNodes([source.id], answer.sources));
      block.append(paragraph);
    });
    answerBox.append(block);
  }
  const qualityFlags = (answer.sources || []).filter(source => source.quality_flag);
  if (qualityFlags.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Source quality note'));
    qualityFlags.forEach(source => {
      block.append(element('p', source.quality_flag.issue));
      const link = element('a', 'Measurement reference');
      link.href = safeURL(source.quality_flag.reference_url);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      block.append(link);
    });
    answerBox.append(block);
  }
  if (answer.diagnosis) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Diagnostic explanation'));
    const paragraph = element('p', answer.diagnosis + ' ');
    paragraph.append(...citationNodes(answer.diagnosis_citations, answer.sources));
    block.append(paragraph);
    answerBox.append(block);
  }
  if (answer.answer_method === 'llm_unverified_general_guidance') {
    const warn = element('div', undefined, 'source-warning');
    warn.append(element('strong', 'Unverified general AI guidance'));
    warn.append(element('p', 'No matching repair manual was found in the GraphFix catalog. These checks are generated from general AI knowledge and are not verified for your specific model.'));
    answerBox.append(warn);
  }
  if (answer.problem_understanding) { answerBox.append(element('h3', 'Problem understood'), element('p', answer.problem_understanding)); }
  if (answer.evidence_summary) {
    const block = element('div', undefined, 'answer-block');
    const summaryHeading = answer.answer_method === 'llm_grounded_synthesis'
      ? 'Grounded guidance'
      : answer.answer_method === 'llm_unverified_general_guidance'
      ? 'Out-of-dataset AI overview'
      : 'Manual evidence summary';
    block.append(element('h3', summaryHeading));
    const paragraph = element('p', answer.evidence_summary + ' ');
    paragraph.append(...citationNodes(answer.summary_citations, answer.sources));
    block.append(paragraph);
    answerBox.append(block);
  }
  if (answer.repair_steps.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', answer.question_scope?.kind === 'access' ||
      answer.question_scope?.kind === 'inspect' ? 'Documented access steps' : 'Documented manual steps'));
    const list = element('ol');
    for (const step of answer.repair_steps) {
      const item = element('li', step.instruction + ' ');
      item.append(...citationNodes(step.citations, answer.sources));
      list.append(item);
    }
    block.append(list);
    answerBox.append(block);
  }
  if ((answer.general_guidance_steps || []).length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'General AI troubleshooting checks (unverified)'));
    const list = element('ol');
    for (const step of answer.general_guidance_steps) {
      list.append(element('li', step.instruction));
    }
    block.append(list);
    answerBox.append(block);
  }
  if (answer.follow_up_question) {
    const block = element('div', undefined, 'answer-block follow-up-box');
    block.append(element('h3', 'Follow-up question'));
    block.append(element('p', answer.follow_up_question));
    answerBox.append(block);
  }
  if (answer.safety_notes.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Safety notes'));
    const list = element('ul');
    answer.safety_notes.forEach(note => {
      const item = element('li', note.note + ' ');
      item.append(...citationNodes(note.citations, answer.sources));
      list.append(item);
    });
    block.append(list);
    answerBox.append(block);
  }
  if (answer.uncertainty) answerBox.append(element('p', answer.uncertainty));
  answerSection.classList.remove('hidden');
}

function renderSources(sources, answer, referenceOnly = false) {
  sourcesBox.replaceChildren();
  if (referenceOnly) {
    if (!sources || !sources.length) {
      sourcesSection.classList.add('hidden');
      return;
    }
    sourcesBox.append(element('p', 'These related guides were retrieved, but their steps have not been verified for your requested task. No repair procedure is being recommended.'));
    const seen = new Set();
    for (const source of sources) {
      if (seen.has(source.doc_id)) continue;
      seen.add(source.doc_id);
      const card = element('article', undefined, 'source');
      card.append(element('h3', source.title), element('p', source.category));
      const link = element('a', 'View original guide for reference');
      link.href = safeURL(source.source_url);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      card.append(link);
      sourcesBox.append(card);
    }
    sourcesSection.classList.remove('hidden');
    return;
  }
  const idByStep = new Map((answer?.sources || []).map(item => [String(item.doc_id) + ':' + String(item.step_id), item.id]));
  const manualRank = new Map();
  sources.forEach(source => {
    if (!manualRank.has(source.doc_id)) manualRank.set(source.doc_id, manualRank.size);
  });
  const displayed = [...sources].sort((a, b) => manualRank.get(a.doc_id) - manualRank.get(b.doc_id) || a.order - b.order);
  for (const source of displayed) {
    const card = element('article', undefined, 'source');
    const head = element('div', undefined, 'source-head');
    const heading = element('div');
    heading.append(element('h3', source.title));
    const id = idByStep.get(String(source.doc_id) + ':' + String(source.step_id));
    heading.append(element('div', `Step ${source.order}${id ? ' · ' + id : ''} · ${source.category}`, 'source-meta'));
    head.append(heading, element('span', source.retrieved_by.join(' + '), 'badge'));
    card.append(head);
    if (source.quality_flag) {
      const note = element('div', undefined, 'source-warning');
      note.append(element('strong', 'Source quality note'));
      note.append(element('p', source.quality_flag.issue));
      const reference = element('a', 'Measurement reference');
      reference.href = safeURL(source.quality_flag.reference_url);
      reference.target = '_blank';
      reference.rel = 'noopener noreferrer';
      note.append(reference);
      card.append(note);
    }
    card.append(element('p', source.text));
    const link = element('a', 'Read original manual');
    link.href = safeURL(source.source_url);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    card.append(link);
    sourcesBox.append(card);
  }
  if (!sources.length) sourcesBox.append(element('p', 'No matching manual steps found. Try a model name, symptom, or part.'));
  sourcesSection.classList.remove('hidden');
}


async function restoreSavedSession() {
  if (!sessionId) return;
  const response = await fetch(`/api/session/${encodeURIComponent(sessionId)}`);
  if (response.status === 404) {
    localStorage.removeItem('graphfix_session_id');
    sessionId = null;
    return;
  }
  if (!response.ok) throw new Error('Cannot restore the saved session. Try reloading.');
  renderState(await response.json());
}

async function ensureSession() {
  if (sessionId) return;
  const response = await fetch('/api/session', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({draft: true})
  });
  if (!response.ok) throw new Error('Could not create a diagnostic session.');
  const state = await response.json();
  sessionId = state.session_id;
  localStorage.setItem('graphfix_session_id', sessionId);
}

function showCase(activeCase) {
  if (!activeCase) {
    caseStatus.textContent = 'New conversation. A case is saved when you send a message.';
    return;
  }
  const appliance = activeCase.appliance || activeCase.model || 'Appliance not identified';
  caseStatus.textContent = `Active case: ${appliance} · ${activeCase.primary_symptom || 'Describe the symptom'} · Context is saved`;
}

newCaseButton.addEventListener('click', async () => {
  button.disabled = newCaseButton.disabled = true;
  document.querySelector('#case-history').disabled = true;
  try {
    if (sessionId) {
      const response = await fetch('/api/case/new', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({session_id: sessionId})
      });
      if (!response.ok) throw new Error('Could not open a new conversation.');
      renderState(await response.json());
    } else {
      renderState({active_case: null, active_case_id: null, cases: [], messages: []});
    }
    document.querySelector('#question').value = '';
    document.querySelector('#observed-test').value = '';
    document.querySelector('#question').focus();
    message.textContent = 'Describe the new problem. Previous cases remain saved.';
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = newCaseButton.disabled = false;
    document.querySelector('#case-history').disabled = false;
  }
});

fetch('/api/health').then(response => response.json()).then(data => {
  status.textContent = `${data.graph_source.toUpperCase()} graph · ${data.llm_configured ? 'Answer provider configured (availability not yet checked)' : 'Manual search ready'}`;
}).catch(() => { status.textContent = 'Service unavailable'; });

form.addEventListener('submit', async event => {
  event.preventDefault();
  const question = document.querySelector('#question').value.trim();
  if (!question) return;
  button.disabled = true;
  newCaseButton.disabled = true;
  document.querySelector('#case-history').disabled = true;
  message.textContent = 'Searching repair manuals…';
  answerSection.classList.add('hidden');
  sourcesSection.classList.add('hidden');
  identificationSection.classList.add('hidden');
  try {
    const fields = {};
    for (const key of ['brand', 'model', 'appliance', 'symptom']) {
      const input = document.querySelector(`#${key}`);
      if (input.value.trim() && input.value.trim() !== input.defaultValue) fields[key] = input.value.trim();
    }
    const observedTest = document.querySelector('#observed-test').value.trim();
    const allowGeneralGuidance = document.querySelector('#allow-general-guidance')?.checked ?? false;
    await ensureSession();
    const response = await fetch('/api/chat', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({session_id: sessionId, question, ...fields, observed_test: observedTest || null,
        mode: document.querySelector('#mode').value, limit: 8, allow_general_guidance: allowGeneralGuidance})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Search failed');
    if (result.answer) renderAnswer(result.answer);
    showCase(result.case);
    renderGraph(result.case?.graph_state);
    renderHistory(result.history, result.safety?.blocked);
    renderSafety(result.safety);
    document.querySelector('#observed-test').value = '';
    document.querySelector('#question').value = '';
    await refreshCases();
    if (result.safety?.blocked) {
      renderSources(result.sources, null, true);
      message.textContent = result.safety.message;
    } else if (result.answer_status === 'observation_recorded') {
      message.textContent = 'Observation saved to this case.';
    } else if (result.answer_status === 'unverified_ai_guidance') {
      if (result.model_identification) renderIdentification(result.model_identification);
      renderSources(result.sources, result.answer, true);
      message.textContent = 'No catalog manual matched. Showing unverified general AI troubleshooting guidance.';
    } else if (result.model_identification) {
      renderIdentification(result.model_identification);
      message.textContent = 'The appliance model needs confirmation. Candidate models are shown below.';
    } else {
      const noProcedure = ['needs_clarification', 'insufficient_evidence', 'out_of_scope', 'model_review_required', 'needs_case_clarification', 'needs_details', 'model_mismatch', 'safety_blocked'].includes(result.answer_status);
      renderSources(result.sources, result.answer, noProcedure);
      message.textContent = result.answer_error || (noProcedure
      ? 'No verified procedure for this question. See the explanation below; related guides are shown for reference.'
      : result.answer_status === 'unconfigured'
      ? 'Showing manual evidence. Configure LLM_PROVIDER for a cited explanation.'
      : `${result.sources.length} manual steps found using ${result.mode} retrieval.`);
    }
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
    newCaseButton.disabled = false;
    document.querySelector('#case-history').disabled = false;
  }
});

function safeURL(value) {
  try { const url = new URL(value); return ['https:', 'http:'].includes(url.protocol) ? url.href : '#'; }
  catch { return '#'; }
}

function renderSafety(safety) {
  const box = document.querySelector('#safety-notice');
  box.textContent = safety?.blocked ? `Safety policy: ${safety.message}` : '';
  box.classList.toggle('hidden', !safety?.blocked);
}

function renderHistory(messages, withholdProcedures = false) {
  const box = document.querySelector('#conversation');
  box.replaceChildren();
  for (const item of messages || []) {
    const card = element('article', undefined, `chat-message ${item.role}`);
    card.append(element('strong', item.role === 'user' ? 'You' : 'GraphFix'));
    let content = item.content;
    let parsed = item.payload || null;
    try {
      const candidate = item.role === 'assistant' ? parsed || JSON.parse(content) : null;
      if (candidate && typeof candidate === 'object') {
        parsed = candidate;
        content = candidate.text || candidate.evidence_summary || candidate.uncertainty || content;
      }
    } catch {}
    card.append(element('p', content));
    const result = parsed?.answer;
    const turnSources = parsed?.sources || result?.sources || [];
    const prefix = `turn-${item.message_id || item.created_at}`;
    const sourceLinks = refs => (refs || []).map(ref => {
      const link = element('a', ref, 'citation');
      link.href = `#${prefix}-${ref}`;
      link.addEventListener('click', () => { const section = document.getElementById(`${prefix}-${ref}`)?.closest('details'); if(section) section.open=true; });
      return link;
    });
    if (result?.summary_citations?.length) card.append(...sourceLinks(result.summary_citations));
    if (result?.repair_steps?.length && !withholdProcedures) {
      const procedure = element('details');
      procedure.append(element('summary', `Documented procedure (${result.repair_steps.length} steps)`));
      const list = element('ol', undefined, 'chat-steps');
      for (const step of result.repair_steps) {
        const li = element('li', step.instruction + ' ');
        li.append(...sourceLinks(step.citations));
        if(step.relevance) li.append(element('small', step.relevance, 'step-relevance'));
        list.append(li);
      }
      procedure.append(list);
      card.append(procedure);
    }
    if ((result?.general_guidance_steps || []).length && !withholdProcedures) {
      const warn = element('p', 'Unverified general AI guidance — no matching manual was found in the catalog.', 'source-warning');
      card.append(warn);
      const procedure = element('details');
      procedure.open = true;
      procedure.append(element('summary', `General AI checks (unverified, ${result.general_guidance_steps.length} checks)`));
      const list = element('ol', undefined, 'chat-steps');
      for (const step of result.general_guidance_steps) {
        const li = element('li', step.instruction + ' ');
        if(step.relevance) li.append(element('small', step.relevance, 'step-relevance'));
        list.append(li);
      }
      procedure.append(list);
      card.append(procedure);
    }
    if (result?.uncertainty) card.append(element('p', result.uncertainty, 'uncertainty-note'));
    if (parsed?.safety?.blocked) card.append(element('p', parsed.safety.message, 'source-warning'));
    for (const note of result?.safety_notes || []) {
      const paragraph=element('p', note.note + ' ', 'source-warning'); paragraph.append(...sourceLinks(note.citations)); card.append(paragraph);
    }
    if (parsed?.next_question && !String(content).includes(parsed.next_question)) card.append(element('p', parsed.next_question, 'next-question'));
    if (turnSources.length) {
      const details=element('details', undefined, 'turn-sources'); details.append(element('summary', 'Sources for this response'));
      for (const source of turnSources) {
        const sourceCard=element('article'); sourceCard.id=`${prefix}-${source.id || source.graph_step_id}`;
        const link=element('a', `${source.id || ''} ${source.title} - step ${source.order}`); link.href=safeURL(source.source_url); link.target='_blank'; link.rel='noopener noreferrer';
        sourceCard.append(link);
        if(source.text && !withholdProcedures) sourceCard.append(element('p',source.text));
        details.append(sourceCard);
      }
      card.append(details);
    }
    if (parsed?.understanding || parsed?.retrieval || parsed?.provider_used) {
      const details=element('details'); details.append(element('summary','How this response was produced'));
      for (const [stage, info] of Object.entries(parsed.provider_stages || {})) {
        details.append(element('p', `${stage === 'nlu' ? 'Turn understanding' : 'Answer generation'}: ${info.provider === 'none' ? 'local' : info.provider}${info.model ? ' (' + info.model + ')' : ''} ? ${info.status.replaceAll('_', ' ')}${info.reason ? ' ? ' + info.reason.replaceAll('_', ' ') : ''}`));
      }
      if(!parsed.provider_stages && parsed.provider_used) details.append(element('p', `Provider: ${parsed.provider_used}${parsed.provider_model ? ' (' + parsed.provider_model + ')' : ''}`));
      if(parsed.understanding) details.append(element('p', `Turn understanding: ${parsed.understanding.source}; intent: ${parsed.understanding.intent}`));
      if(parsed.retrieval) details.append(element('p', `Retrieval: ${parsed.retrieval.mode}. Search concepts: ${(parsed.retrieval.search_concepts || []).join(', ')}`));
      if(result?.validation) details.append(element('p', `Evidence review: ${result.validation.semantic_review}`));
      card.append(details);
    }
    box.append(card);
  }
  if (!box.children.length) box.append(element('p', 'Describe the problem to begin. Your case history will appear here.'));
  box.scrollTop = box.scrollHeight;
}

function renderGraph(graph) {
  renderDiagnosticOverview(graph);
  const box = document.querySelector('#diagnostic-graph');
  box.replaceChildren();
  if (!graph?.nodes?.length) { box.append(element('p', 'No diagnostic facts recorded yet.')); return; }
  box.append(element('p', `Stage: ${graph.state.replaceAll('_', ' ')}. Diagnosis remains unconfirmed.`, 'stage'));
  if (graph.next_question) box.append(element('p', graph.next_question, 'next-question'));
  const types = [...new Set(graph.nodes.map(n => n.type))];
  for (const type of types) {
    const group = element('details');
    group.open = ['Appliance', 'Model', 'Symptom', 'FaultHypothesis', 'Observation', 'PendingQuestion'].includes(type);
    group.append(element('summary', `${type} (${graph.nodes.filter(n => n.type === type).length})`));
    for (const node of graph.nodes.filter(n => n.type === type)) {
      const card = element('div', undefined, 'graph-node');
      card.append(element('strong', node.label), element('p', `${node.status} · Source: ${node.provenance}`));
      if (node.data?.reported_at) card.append(element('p', `Reported ${new Date(node.data.reported_at).toLocaleString()}`));
      if (node.data?.limitation) card.append(element('p', node.data.limitation));
      if (node.data?.quality_flag?.issue) card.append(element('p', node.data.quality_flag.issue, 'source-warning'));
      if (node.data?.source_url) {
        const link = element('a', 'Original manual'); link.href = safeURL(node.data.source_url);
        link.target = '_blank'; link.rel = 'noopener noreferrer'; card.append(link);
      }
      const relationships = graph.edges.filter(e => e.source === node.id || e.target === node.id);
      for (const edge of relationships) {
        const other = graph.nodes.find(n => n.id === (edge.source === node.id ? edge.target : edge.source));
        card.append(element('p', `${edge.source === node.id ? '→' : '←'} ${edge.type}: ${other?.label || 'Unknown'} (${edge.provenance})`, 'relationship'));
      }
      group.append(card);
    }
    box.append(group);
  }
}

function populateCases(state) {
  const selector = document.querySelector('#case-history');
  selector.replaceChildren();
  if (!state.active_case_id) {
    const draft = element('option', 'New conversation'); draft.value = ''; selector.append(draft);
  }
  for (const item of state.cases) {
    const option = element('option', `${item.model || item.appliance || 'Unidentified appliance'} · ${item.primary_symptom || 'New case'}`);
    option.value = item.case_id; option.selected = item.case_id === state.active_case_id;
    selector.append(option);
  }
}

function renderState(state) {
  showCase(state.active_case);
  populateCases(state);
  const caseMessages = state.messages.filter(m => m.case_id === state.active_case_id);
  renderHistory(caseMessages, state.active_case?.graph_state?.state === 'professional_assistance_recommended');
  renderGraph(state.active_case?.graph_state);
  for (const key of ['model', 'appliance', 'brand', 'symptom']) {
    const input = document.querySelector(`#${key}`);
    input.defaultValue = state.active_case?.[key === 'symptom' ? 'primary_symptom' : key] || '';
    input.value = input.defaultValue;
  }
  const constraint = state.active_case?.graph_state?.nodes?.find(n => n.type === 'SafetyConstraint');
  renderSafety(constraint && state.active_case?.graph_state?.state === 'professional_assistance_recommended' ? {blocked: true, message: constraint.label} : null);

  // Restore the latest structured answer/sources when switching cases or reloading.
  answerSection.classList.add('hidden');
  sourcesSection.classList.add('hidden');
  identificationSection.classList.add('hidden');
  const lastAssistant = [...caseMessages].reverse().find(m => m.role === 'assistant');
  if (lastAssistant) {
    try {
      const parsed = JSON.parse(lastAssistant.content);
      if (parsed && typeof parsed === 'object') {
        if (parsed.answer) renderAnswer(parsed.answer);
        if (parsed.model_identification) renderIdentification(parsed.model_identification);
        if (Array.isArray(parsed.sources) && parsed.sources.length) {
          const noProc = ['needs_clarification', 'insufficient_evidence', 'out_of_scope', 'model_review_required', 'needs_case_clarification', 'needs_details', 'model_mismatch', 'safety_blocked'].includes(parsed.answer_status);
          renderSources(parsed.sources, parsed.answer, Boolean(parsed.safety?.blocked) || noProc);
        }
      }
    } catch {}
  }
}

async function refreshCases() {
  const response = await fetch(`/api/session/${encodeURIComponent(sessionId)}`);
  if (!response.ok) throw new Error('The turn was submitted, but case history could not be refreshed. Reload to restore it.');
  const state = await response.json();
  populateCases(state);
  for (const key of ['model', 'appliance', 'brand', 'symptom']) {
    const input = document.querySelector(`#${key}`);
    input.defaultValue = state.active_case?.[key === 'symptom' ? 'primary_symptom' : key] || '';
    input.value = input.defaultValue;
  }
}

document.querySelector('#case-history').addEventListener('change', async event => {
  if (!event.target.value) return;
  button.disabled = true; newCaseButton.disabled = true;
  try {
    const response = await fetch('/api/case/restore', {method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({session_id: sessionId, case_id: event.target.value})});
    if (!response.ok) throw new Error('Could not restore this case.');
    renderState(await response.json());
    message.textContent = 'Saved case restored.';
  } catch(error) { message.textContent = error.message; }
  finally { button.disabled = false; newCaseButton.disabled = false; }
});

button.disabled = true;
newCaseButton.disabled = true;
restoreSavedSession().catch(error => { message.textContent = error.message; }).finally(() => {
  button.disabled = false; newCaseButton.disabled = false;
});

// Standard chat keyboard interaction; Shift+Enter retains multiline input.
document.querySelector('#question').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !button.disabled) {
    event.preventDefault(); form.requestSubmit();
  }
});
document.querySelector('#copy-answer').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(answerBox.innerText); message.textContent = 'Answer copied.'; }
  catch { message.textContent = 'Copy was unavailable. Select the answer text to copy it.'; }
});

function renderDiagnosticOverview(graph) {
  const nodes = graph?.nodes || [];
  const activeHypotheses = nodes.filter(n => n.type === 'FaultHypothesis' && n.data.review_status === 'approved' && n.status !== 'inactive_requires_rule_review');
  const has = type => nodes.some(n => n.type === type);
  const progress = document.querySelector('#diagnostic-progress');
  progress.replaceChildren();
  const rows = [
    ['Appliance', has('Model') ? 'Model supplied; compatibility still depends on the manual' : 'Exact model needed'],
    ['Problem', has('Symptom') ? 'Symptom recorded' : 'Describe what happens'],
    ['Evidence', nodes.some(n => n.type === 'ManualEvidence' && n.data.compatible) ? 'Matching manual retrieved' : 'No compatible manual established'],
    ['Possible causes', activeHypotheses.length ? 'Unconfirmed candidates available below' : 'Insufficient evidence for a candidate'],
    ['Next action', graph?.state === 'professional_assistance_recommended' ? 'Qualified service recommended' : graph?.next_question || 'Continue the conversation; no fault is confirmed']
  ];
  for (const [label, value] of rows) {
    const item = element('p'); item.append(element('strong', label + ': '), document.createTextNode(value)); progress.append(item);
  }
  const box = document.querySelector('#possible-causes'); box.replaceChildren();
  for (const hypothesis of activeHypotheses) {
    const card = element('article', undefined, 'cause-card');
    card.append(element('h3', hypothesis.label), element('p', hypothesis.data.limitation || 'This possibility is not a confirmed diagnosis.'));
    for (const [key, label] of [['supporting_evidence','Supporting reports'], ['contradicting_evidence','Contradicting reports']]) {
      const texts = (hypothesis.data[key] || []).map(id => nodes.find(n => n.id === id)?.label).filter(Boolean);
      card.append(element('p', label + ': ' + (texts.join(' ') || 'None recorded') + '. User reports are unverified.'));
    }
    card.append(element('p', 'Rule review: ' + hypothesis.data.review_status + ' | Missing conditions: ' + ((hypothesis.data.missing_evidence || []).join(', ') || 'None; reports still need independent verification')));
    const evidence = (graph.edges || []).filter(e => e.source === hypothesis.id && e.type === 'DOCUMENTED_BY');
    for (const edge of evidence) {
      const manual = nodes.find(n => n.id === edge.target);
      if (manual?.data?.source_url) {
        const link = element('a', manual.label); link.href = safeURL(manual.data.source_url);
        link.target = '_blank'; link.rel = 'noopener noreferrer'; card.append(link);
      }
    }
    box.append(card);
  }
  if (!box.children.length) box.append(element('p', 'Root cause not established from the available documentation and observations.'));
}

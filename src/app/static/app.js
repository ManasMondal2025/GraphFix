const form = document.querySelector('#question-form');
const message = document.querySelector('#message');
const answerSection = document.querySelector('#answer-section');
const sourcesSection = document.querySelector('#sources-section');
const answerBox = document.querySelector('#answer');
const sourcesBox = document.querySelector('#sources');
const button = document.querySelector('#submit');
const status = document.querySelector('#system-status');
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
    if (candidate.has_model_code) {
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

function citationNodes(refs) {
  return (refs || []).map(ref => element('span', ref, 'citation'));
}

function renderAnswer(answer) {
  answerBox.replaceChildren();
  const manualWarnings = (answer.sources || []).filter(source => /\b(DANGER|WARNING)\b/i.test(source.text));
  if (manualWarnings.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Manual safety warning'));
    manualWarnings.slice(0, 2).forEach(source => {
      const paragraph = element('p', source.text + ' ');
      paragraph.append(...citationNodes([source.id]));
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
      link.href = source.quality_flag.reference_url;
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
    paragraph.append(...citationNodes(answer.diagnosis_citations));
    block.append(paragraph);
    answerBox.append(block);
  }
  if (answer.evidence_summary) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Manual evidence summary'));
    const paragraph = element('p', answer.evidence_summary + ' ');
    paragraph.append(...citationNodes(answer.summary_citations));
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
      item.append(...citationNodes(step.citations));
      list.append(item);
    }
    block.append(list);
    answerBox.append(block);
  }
  if (answer.safety_notes.length) {
    const block = element('div', undefined, 'answer-block');
    block.append(element('h3', 'Safety notes'));
    const list = element('ul');
    answer.safety_notes.forEach(note => {
      const item = element('li', note.note + ' ');
      item.append(...citationNodes(note.citations));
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
    sourcesBox.append(element('p', 'These related guides were retrieved, but their steps have not been verified for your requested task. No repair procedure is being recommended.'));
    const seen = new Set();
    for (const source of sources) {
      if (seen.has(source.doc_id)) continue;
      seen.add(source.doc_id);
      const card = element('article', undefined, 'source');
      card.append(element('h3', source.title), element('p', source.category));
      const link = element('a', 'View original guide for reference');
      link.href = source.source_url;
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
      reference.href = source.quality_flag.reference_url;
      reference.target = '_blank';
      reference.rel = 'noopener noreferrer';
      note.append(reference);
      card.append(note);
    }
    card.append(element('p', source.text));
    const link = element('a', 'Read original manual');
    link.href = source.source_url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    card.append(link);
    sourcesBox.append(card);
  }
  if (!sources.length) sourcesBox.append(element('p', 'No matching manual steps found. Try a model name, symptom, or part.'));
  sourcesSection.classList.remove('hidden');
}

fetch('/api/health').then(response => response.json()).then(data => {
  status.textContent = `${data.graph_source.toUpperCase()} graph · ${data.llm_configured ? 'Cited answers ready' : 'Manual search ready'}`;
}).catch(() => { status.textContent = 'Service unavailable'; });

form.addEventListener('submit', async event => {
  event.preventDefault();
  const question = document.querySelector('#question').value.trim();
  if (!question) return;
  button.disabled = true;
  message.textContent = 'Searching repair manuals…';
  answerSection.classList.add('hidden');
  sourcesSection.classList.add('hidden');
  identificationSection.classList.add('hidden');
  try {
    const model = document.querySelector('#model').value.trim();
    const symptom = document.querySelector('#symptom').value.trim();
    const observedTest = document.querySelector('#observed-test').value.trim();
    const response = await fetch('/api/assist', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question, model, symptom, observed_test: observedTest,
        mode: document.querySelector('#mode').value, limit: 8, generate: true})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'Search failed');
    if (result.answer) renderAnswer(result.answer);
    if (result.model_identification) {
      renderIdentification(result.model_identification);
      message.textContent = 'The appliance model needs confirmation. Candidate models are shown below.';
    } else {
      const noProcedure = ['needs_clarification', 'insufficient_evidence', 'out_of_scope', 'model_review_required'].includes(result.answer_status);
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
  }
});

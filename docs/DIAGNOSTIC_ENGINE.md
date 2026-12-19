# Diagnostic rules and case evidence

GraphFix C removes title-only fault generation. A component named in a matching manual produces a Component node with DOCUMENTED_BY evidence, not a FaultHypothesis.

## Rule catalog and review

Production data: data/diagnostic/rules.json. Schema: data/diagnostic/rule.schema.json. Validation/evaluation: src/conversation/rules.py. The catalog currently contains ZERO approved rules. That is an explicit knowledge gap, not a hidden fallback.

A rule contains ID, positive version, status, exact applicable model labels, symptom phrases, component, hypothesis, source reference, conditions and review details. Status is draft, pending_expert_review, approved, rejected or deprecated. Each source includes doc_id, step_id, URL and a complete source sentence. Each condition includes ID, description, optional subject, positive/negative reported phrases, question and its source.

Only approved records with nonempty reviewer, reviewed_at and review_notes can apply. The model and symptom must match the rule's normalized applicability. Rule and condition quotations must match retrieved, unflagged source sentences and source identifiers. Missing, malformed, unsupported-version and duplicate-ID catalogs fail closed. No chat endpoint or LLM can approve a rule.

Review workflow: obtain an authoritative model-specific diagnostic statement; preserve its complete sentence and source identifiers; draft applicability, conditions and questions; have a qualified reviewer assess causation, exclusions, prerequisites, units and safety; record the review and version; run tests before enabling the rule. Existing replacement instructions cannot be relabeled diagnostic evidence. Review metadata is a local trust boundary, not a digital signature; only trusted maintainers should edit these files.

## Evidence and hypotheses

A validated rule plus relevant positive or negative case reports is required to create a hypothesis. Conditions are evaluated as missing, unchecked, uncertain_report, supported_by_report, contradicted_by_report or conflicting_reports. All observations remain user_report / verified=false. The evaluator restricts reports to the relevant subject and a following pronoun clause; questions, uncertainty and unrecognized negation do not become positive evidence. This conservative phrase matcher does not understand arbitrary natural-language entailment.

Hypothesis state is incomplete_evidence, supported_by_report, contradicted_by_report or conflicting_reports. Data includes rule/version/reviewer, condition results, missing conditions and observation IDs. EVALUATED_BY and DOCUMENTED_BY preserve review/source links. No percentage confidence is computed; diagnosis_confirmed is always false. There is no trusted physical measurement ingestion or automatic confirmation path.

Legacy title-derived hypotheses are retained for audit and marked inactive_requires_rule_review when the case is updated; the cause cards hide them even before that update. Old cases and messages are not deleted or migrated. A source-grounded procedure can be available without a supported fault diagnosis.

## Conversation

The existing SQLite case/session/message tables remain. Sticky identity and symptom, explicit new-case handling, ambiguous-switch clarification, case ownership, restoration and bounded history remain in force. Model context uses up to eight recent messages with 2,000 characters each; the retrieval query is capped at 5,000 characters. Reports and tests remain distinct from instructions to perform a test.

Missing intake facts are requested first. Applicable reviewed conditions may supply unanswered, safety-screened questions. Otherwise the app asks about already-visible behavior and does not repeat identical questions. This is not an information-gain optimizer.

Tests use explicitly synthetic reviewed fixtures under tests/conftest.py, never installed in the production catalog. They test positive, negative, uncertain, unchecked, missing, conflicting, cross-component, question, bad-source, wrong-model and unreviewed-rule cases. Fixture approval is not a real appliance expert approval.

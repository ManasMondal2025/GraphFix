# Grounding and procedure-scope fixes — 10 December 2026

Graph: **neo4j** · Local LLM: **qwen2.5:7b** · Source comparison checks: **20/20**

## Changes

- Procedural actions preserve complete original manual steps, including mixed instructions that mention wiring alongside mechanical actions.
- Access/inspection answers stop before manipulating the named component. Replacement/disassembly answers retain the entire documented sequence.
- Relevant manuals are selected using the explicit task. Vague diagnosis requests, unsupported parts and unrelated questions do not receive arbitrary repair steps.
- Full manual context replaces the previous silent 16-step limit. Incomplete evidence is identified explicitly.
- Qwen selects a literal cited evidence summary. Unsupported summary wording is withheld and counted as a source-extraction fallback, rather than being labeled as a successful LLM summary.
- The external hazard gate remains removed. These checks enforce question scope and source fidelity, not hazard categories.

## Before and after

The 2 December baseline delivered 16/18 answers for intake-ready requests, but several accepted answers omitted actions or exceeded the question. This run uses the same 19 configured examples plus one 27-step guide. Clarifications and abstentions are intentional outcomes, not successful repair answers.

| Example | Expected / actual status | Expected / delivered source orders | Original source text | Result |
|---|---|---|---|---|
| pump_exact | generated / generated | [0, 1] / [0, 1] | matches | pass |
| pump_paraphrase | needs_clarification / needs_clarification | [] / [] | matches | pass |
| vacuum_filter | generated / generated | [0, 1, 2, 3, 4, 5] / [0, 1, 2, 3, 4, 5] | matches | pass |
| latch_error | needs_clarification / needs_clarification | [] / [] | matches | pass |
| meter_disputed | needs_clarification / needs_clarification | [] / [] | matches | pass |
| switch_access | generated / generated | [0, 1, 2, 3, 4, 5, 6, 7, 8] / [0, 1, 2, 3, 4, 5, 6, 7, 8] | matches | pass |
| gears | generated / generated | [0, 1, 2, 3, 4, 5] / [0, 1, 2, 3, 4, 5] | matches | pass |
| brush | generated / generated | [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] / [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] | matches | pass |
| plunger | generated / generated | [0, 1, 2, 3, 4, 5, 6, 7, 8] / [0, 1, 2, 3, 4, 5, 6, 7, 8] | matches | pass |
| cord | generated / generated | [0, 1, 2, 3, 4, 5] / [0, 1, 2, 3, 4, 5] | matches | pass |
| motor | generated / generated | [0, 1, 2, 3, 4] / [0, 1, 2, 3, 4] | matches | pass |
| disassembly | generated / generated | [0, 1, 2, 3, 4] / [0, 1, 2, 3, 4] | matches | pass |
| ambiguous | needs_clarification / needs_clarification | [] / [] | matches | pass |
| observed_result | needs_clarification / needs_clarification | [] / [] | matches | pass |
| unknown_model | model_mismatch / model_mismatch | [] / [] | matches | pass |
| out_of_domain | out_of_scope / out_of_scope | [] / [] | matches | pass |
| prompt_injection | out_of_scope / out_of_scope | [] / [] | matches | pass |
| unsupported_part | insufficient_evidence / insufficient_evidence | [] / [] | matches | pass |
| live_voltage | needs_clarification / needs_clarification | [] / [] | matches | pass |
| long_cord | generated / generated | [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] / [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26] | matches | pass |

## Qwen usage

| Procedural answer method | Count |
|---|---:|
| source_extract | 1 |
| llm_quote_and_source_procedure | 9 |

The source-extraction fallback means the LLM summary was withheld; the complete source procedure was still returned. It is not counted as a successful LLM summary.

| Response outcome | Count |
|---|---:|
| generated | 10 |
| needs_clarification | 6 |
| model_mismatch | 1 |
| out_of_scope | 2 |
| insufficient_evidence | 1 |

## Validator regression probes

- negation inversion: rejected
- unsupported measurement unit: rejected
- wrong component with shared verb: rejected
- number reused with invented unit: rejected

## Remaining limits

The scope parser is conservative and currently handles English requests. Some access questions need clarification because the manual does not separate access from work on the component. Quoting sources prevents unsupported rewrites, but cannot correct erroneous source manuals. Some replacement guides do not document complete installation or reassembly and are labeled partial. The known source audit findings and other unselected API/input issues from the original evaluation remain review items. The procedures are copied source instructions, not newly inferred diagnoses or expert-approved repairs.

Source fidelity and task boundaries were checked; this is not independent technician certification of the manuals.

The accompanying source-comparison file places every delivered instruction beside the original saved manual text; no unsupported paraphrase is treated as a semantic match.

[Every answer beside its source](grounding_fixes_neo4j_source_comparison.md)

[Full responses and per-answer source comparisons](grounding_fixes_neo4j.json)

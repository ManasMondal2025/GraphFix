# Independent safety policy

src/generation/safety.py policy version 2 screens user context and selected expanded manual text before generation. It covers lexical patterns for live electricity, stored energy/high voltage, gas, refrigerant/sealed systems, microwave internals, fire/overheating, water/electricity, mechanical hazards, internal electrical work and safety bypasses.

GraphFix C adds paraphrases including while plugged in, tingling shock, rotten eggs, burning smells, shorting an interlock and taping down a safety switch. Narrow definition-only questions such as "What is a capacitor?" are not blocked on their wording alone. Hazardous retrieved procedures still block them. The application is not a general educational question-answering service.

A block prevents the provider call, returns references without procedural excerpts and supplies a policy notice with deterministic_safety_policy provenance. Policy notices do not acquire manual citations. Unselected source excerpts are screened separately. A later hazardous turn suppresses earlier procedural text in that case graph. The public generate_answer function repeats the safety check for non-HTTP callers.

Direct retrieval and low-level source-composition helpers are research primitives, not safety-approved advice APIs. No LLM output can turn a failed safety gate into permission. Unit/API tests check blocked provider calls, excerpt suppression and selected paraphrases; browser checks do not physically perform repairs.

Known limits: English regex screening can miss paraphrases, synonyms, context and multilingual hazards, and can overblock harmless references. Absence of a match does not certify a procedure as safe. Some manuals themselves lack prerequisites or contain source defects; preserving source wording does not validate it mechanically. Professional review remains required before real-world reliance. No broad safety certification or full hazard recall is claimed.

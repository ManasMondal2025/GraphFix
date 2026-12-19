# Model identity and compatibility

The application distinguishes missing_identification, exact_model_match, verified_compatible_model, related_unverified_model, unsupported_model and conflicting_model_information.

Exact catalog matching uses normalized model tokens in category metadata. It is not an alias database or an assertion that the physical appliance has been identified. A title alone cannot establish identity. Conflicting title/category numeric identifiers require review. The user must read their product label. A different catalog model explicitly named in the question triggers clarification even when tiered retrieval is filtered to the saved model.

Cross-model compatibility lives in data/diagnostic/compatibility.json, with schema compatibility.schema.json. Records need ID/version, requested model, manual model, review status, reviewer/date/notes and a complete source quote with manual/step/URL. Only approved, source-validated records for the selected document can unlock verified compatibility. Current approved records: ZERO. Related names, adjacent model numbers, suffixes and spelling similarity do not authorize repair steps.

The registry is consulted by application intake and tiered retrieval. Source-validated approved records can add their specific documents to the allowed retrieval scope. This expansion is tested with synthetic records; no production cross-model equivalence has been approved or demonstrated.

Identification suggestions are catalog labels for the user to compare, not automatic corrections. Misspelled names remain unsupported; no manufacturer alias or regional equivalence is invented. Generic product descriptors in `DESCRIPTOR_NOISE` (such as `electric`, `stainless`, `steel`, `plus`, `mini`, `pro`, `digital`, `smart`) are excluded from single-word overlap probes so out-of-dataset appliances (e.g., electric kettles) do not match unrelated catalog items (e.g., electric stick blenders).

Current unseen challenge uses seed 20261210: 20 randomly generated fictional identifiers plus 20 randomly selected real catalog labels with unverified numeric suffixes, across five modes (200 requests). Each generated full identity is checked absent from the saved catalog. All withheld unsupported procedures. This tests abstention, not real manufacturer compatibility, typo correction or diagnostic accuracy. Additional curated cases and their exact inputs are in data/challenges/model_variants.json.

# GraphRAG evaluation

Graph source: **neo4j** · Queries: **8** · k: **5**

| Mode | Recall@k | MRR | Step metadata valid |
|---|---:|---:|---|
| vector | 1.000 | 1.000 | yes |
| graph | 0.875 | 0.875 | yes |
| hybrid | 1.000 | 1.000 | yes |
| tiered_graph | 1.000 | 1.000 | yes |
| tiered_hybrid | 1.000 | 1.000 | yes |

## Query outcomes

| Query | Expected manual | Vector | Graph | Hybrid | Tiered graph | Tiered hybrid |
|---|---|---:|---:|---:|---:|---:|
| Kenmore HE3 washer F-DL door lock error | 3533 | 1 | 1 | 1 | 1 | 1 |
| Keurig K75 water pump replacement | 4343 | 1 | 1 | 1 | 1 | 1 |
| clean Roomba 4100 air filter | 3936 | 1 | 1 | 1 | 1 | 1 |
| Kenwood Chef A701A new feet replacement | 10258 | 1 | 1 | 1 | 1 | 1 |
| test Starbucks Barista heating element | 4913 | 1 | 1 | 1 | 1 | 1 |
| F-DL washer door will not open | 3533 | 1 | 1 | 1 | 1 | 1 |
| Roomba 4100 filter clogged with dust | 3936 | 1 | — | 1 | 1 | 1 |
| Starbucks Barista is not heating water | 4913 | 1 | 1 | 1 | 1 | 1 |

Answer quality: **run** (tiered_hybrid; answer context k=8).

Automated answer checks require valid citations, one manual per repair step, and source step order, with a cited unplug instruction moved before access. Human review is still required to judge diagnostic correctness, omitted safety steps, and practical usefulness.

| Query | Answer mode | Structure | Cited steps | Validation notes |
|---|---|---|---:|---|
| Kenmore HE3 washer F-DL door lock error | tiered_hybrid | validated | 3 | — |
| Keurig K75 water pump replacement | tiered_hybrid | validated | 4 | — |
| clean Roomba 4100 air filter | tiered_hybrid | validated | 6 | — |
| Kenwood Chef A701A new feet replacement | tiered_hybrid | validated | 5 | — |
| test Starbucks Barista heating element | tiered_hybrid | validated | 4 | — |
| F-DL washer door will not open | tiered_hybrid | validated | 3 | — |
| Roomba 4100 filter clogged with dust | tiered_hybrid | validated | 6 | — |
| Starbucks Barista is not heating water | tiered_hybrid | failed | 0 | LLM answer failed citation or format checks: Do not recommend replacement from flagged meter evidence |

The labeled queries cover five known manuals; these scores are a smoke comparison, not a general accuracy estimate.

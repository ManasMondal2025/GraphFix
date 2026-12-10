# GraphRAG evaluation

Graph source: **csv** · Queries: **8** · k: **5**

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

Answer quality: **not_run_no_llm_key** (no modes; answer context k=None).

Automated answer checks require valid citations, one manual per repair step, and source step order, with a cited unplug instruction moved before access. Human review is still required to judge diagnostic correctness, omitted safety steps, and practical usefulness.

The labeled queries cover five known manuals; these scores are a smoke comparison, not a general accuracy estimate.

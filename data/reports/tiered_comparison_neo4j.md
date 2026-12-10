# Tiered graph retrieval comparison

Graph source: **neo4j** · Queries: **28** · k: **5**

| Mode | Recall@5 | MRR | Top-1 manual | Median latency (ms) |
|---|---:|---:|---:|---:|
| graph | 0.929 | 0.929 | 0.929 | 6.1 |
| tiered_graph | 1.000 | 1.000 | 1.000 | 12.2 |
| hybrid | 1.000 | 1.000 | 1.000 | 22.6 |
| tiered_hybrid | 1.000 | 1.000 | 1.000 | 30.5 |

## Paired changes

### tiered_graph

Gains: **2** · Regressions: **0**

- Gain: Roomba 4100 filter clogged with dust
- Gain: Keurig BVMC-KG5 is clogged

### tiered_hybrid

Gains: **0** · Regressions: **0**

- No top-5 changes.

The eight original cases plus twenty additional queries labeled from distinct manual titles form a small known-manual smoke set. Results do not establish general accuracy, and latency reflects one local run after model startup.

"""Rank graph evidence by manual, then select steps across manuals.

Tier 1 identifies manuals by their titles and linked problem, component, and
category entities. Tier 2 uses linked part, tool, and action entities to choose
steps within those manuals. Two steps per manual prevent a single guide from
filling every result slot before another plausible guide is shown.
"""

from __future__ import annotations

from collections import defaultdict


SIGNAL_WEIGHT = {"Manual": 4.0, "Problem": 3.0, "Component": 2.0,
                 "Part": 1.5, "Tool": 0.5, "Category": 0.25,
                 "RepairAction": 0.25}
STEP_TYPES = {"Part", "Tool", "RepairAction"}


def rank_tiered_steps(rows: list[dict], step_to_chunk: dict[str, str],
                      metadata: dict, limit: int) -> list[dict]:
    """Return one ranked graph row per step using two levels of graph evidence."""
    manual_signals = defaultdict(dict)
    step_signals = defaultdict(lambda: defaultdict(float))
    representative = {}
    for row in rows:
        step_id = row["step_id"]
        chunk_id = step_to_chunk.get(step_id)
        if chunk_id is None:
            continue
        manual = metadata[chunk_id]["doc_id"]
        kind = row["match_type"]
        overlap = int(row["overlap"])
        signal = (kind, row["match_name"])
        manual_signals[manual][signal] = max(
            manual_signals[manual].get(signal, 0), overlap)
        if kind in STEP_TYPES:
            step_signals[manual][step_id] = max(
                step_signals[manual][step_id], overlap * SIGNAL_WEIGHT[kind])
        else:
            step_signals[manual][step_id] += 0.001
        representative.setdefault(step_id, row)

    def manual_score(manual: str) -> float:
        # One strongest signal per type stops repeated generic category nodes
        # from outweighing a precise model or symptom match.
        strongest = defaultdict(float)
        for (kind, _name), overlap in manual_signals[manual].items():
            strongest[kind] = max(strongest[kind], overlap * SIGNAL_WEIGHT.get(kind, 0))
        return sum(strongest.values())

    manuals = sorted(manual_signals, key=lambda manual: (-manual_score(manual), manual))
    output = []
    for manual in manuals:
        steps = sorted(step_signals[manual],
                       key=lambda step_id: (-step_signals[manual][step_id],
                                            int(metadata[step_to_chunk[step_id]]["order"]),
                                            step_id))
        for step_id in steps[:2]:
            output.append(representative[step_id])
            if len(output) == limit:
                return output
    # If there are fewer than limit/2 manuals, use their remaining steps.
    for manual in manuals:
        steps = sorted(step_signals[manual],
                       key=lambda step_id: (-step_signals[manual][step_id],
                                            int(metadata[step_to_chunk[step_id]]["order"]),
                                            step_id))
        for step_id in steps[2:]:
            output.append(representative[step_id])
            if len(output) == limit:
                return output
    return output

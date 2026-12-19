"""Read-only graph adapter for demos and evaluation without a Neo4j server.

It reads the same exported nodes and relationships that were imported into
Neo4j. Production deployments can select ``Neo4jGraph`` instead.
"""

import csv
import re
from collections import defaultdict
from pathlib import Path

from src.retrieval.hybrid import ROOT


class LocalGraph:
    def __init__(self, root: Path = ROOT):
        directory = root / "data" / "graph_dataset"
        with (directory / "nodes.csv").open(newline="", encoding="utf-8") as fh:
            self.nodes = {row["entity_id"]: row for row in csv.DictReader(fh)}
        self.relationships = []
        self.manual_steps = defaultdict(list)
        self.entity_manuals = defaultdict(set)
        self.entity_steps = defaultdict(set)
        self.previous = {}
        self.following = {}
        self.step_entities = defaultdict(list)
        self.manual_entities = defaultdict(list)
        with (directory / "relationships.csv").open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                src, dst, kind = (row["source_entity_id"], row["target_entity_id"],
                                  row["relationship_type"])
                self.relationships.append(dict(source=src, target=dst, type=kind))
                if kind == "HAS_STEP":
                    self.manual_steps[src].append(dst)
                elif kind in {"HAS_PROBLEM", "HAS_COMPONENT", "BELONGS_TO_CATEGORY"}:
                    self.entity_manuals[dst].add(src)
                    self.manual_entities[src].append(self.nodes[dst]["entity_name"])
                elif kind in {"REQUIRES_TOOL", "USES_PART", "REPAIRED_BY"}:
                    self.entity_steps[dst].add(src)
                    self.step_entities[src].append(self.nodes[dst]["entity_name"])
                elif kind == "NEXT_STEP":
                    self.following[src] = dst
                    self.previous[dst] = src
        self.step_manual = {}
        for manual, steps in self.manual_steps.items():
            for step in steps:
                self.step_manual[step] = manual

    def close(self) -> None:
        pass

    def matching_steps(self, terms: list[str], limit: int) -> list[dict]:
        if not terms:
            return []
        branches = ("MANUAL", "MANUAL_ENTITY", "STEP_ENTITY")
        result = []
        for branch in branches:
            matches = []
            for node in self.nodes.values():
                kind = node["entity_type"]
                if branch == "MANUAL" and kind != "MANUAL":
                    continue
                if branch == "MANUAL_ENTITY" and kind not in {"PROBLEM", "COMPONENT", "CATEGORY"}:
                    continue
                if branch == "STEP_ENTITY" and kind not in {"TOOL", "PART", "REPAIR_ACTION"}:
                    continue
                overlap = sum(
                    (term in node["normalized_name"] if len(term) >= 3
                     else bool(re.search(r"\b" + re.escape(term) + r"\b", node["normalized_name"])))
                    for term in terms
                )
                if overlap:
                    priority = ({"PROBLEM": 0, "COMPONENT": 1, "CATEGORY": 2}
                                if branch == "MANUAL_ENTITY" else
                                {"PART": 0, "TOOL": 1, "REPAIR_ACTION": 2}).get(kind, 0)
                    matches.append((overlap, priority, node["entity_id"], node))
            matches.sort(key=lambda item: (-item[0], item[1], item[2]))
            candidates = []
            for overlap, priority, entity_id, node in matches[:15]:
                if branch == "MANUAL":
                    step_ids = self.manual_steps[entity_id]
                elif branch == "MANUAL_ENTITY":
                    step_ids = [step for manual in sorted(self.entity_manuals[entity_id])
                                for step in self.manual_steps[manual]]
                else:
                    step_ids = self.entity_steps[entity_id]
                for step_id in step_ids:
                    candidates.append({"step_id": step_id, "match_name": node["entity_name"],
                                       "match_type": "Manual" if branch == "MANUAL" else
                                                     {"REPAIR_ACTION": "RepairAction"}.get(
                                                         node["entity_type"], node["entity_type"].title()),
                                       "overlap": overlap, "priority": priority,
                                       "entity_id": entity_id})
            candidates.sort(key=lambda item: (-item["overlap"], item["priority"],
                                              item["entity_id"], item["step_id"]))
            result.extend({k: v for k, v in hit.items() if k not in {"entity_id", "priority"}}
                          for hit in candidates[:limit])
        return result

    def neighbors(self, step_ids: list[str]) -> list[dict]:
        rows = []
        for step_id in step_ids:
            manual = self.step_manual.get(step_id)
            if manual:
                rows.append({"seed_id": step_id, "manual_id": manual,
                             "previous_id": self.previous.get(step_id),
                             "following_id": self.following.get(step_id),
                             "step_entities": self.step_entities[step_id],
                             "manual_entities": self.manual_entities[manual]})
        return rows


    def scoped_edges(self, manual_ids: list[str], limit: int = 400) -> list[dict]:
        manuals = set(manual_ids)
        steps = {step for manual in manuals for step in self.manual_steps.get(manual, [])}
        return [e for e in self.relationships if
                (e['source'] in manuals or e['source'] in steps)
                and (e['type'] != 'NEXT_STEP' or e['target'] in steps)][:limit]

    def manual_summaries(self, manual_ids: list[str]) -> dict[str, dict]:
        summaries = {}
        for mid in manual_ids:
            tools, parts, components, problems, categories = set(), set(), set(), set(), set()
            for e in self.relationships:
                if e["source"] == mid:
                    node = self.nodes.get(e["target"])
                    if not node:
                        continue
                    if e["type"] == "HAS_COMPONENT":
                        components.add(node["entity_name"])
                    elif e["type"] == "HAS_PROBLEM":
                        problems.add(node["entity_name"])
                    elif e["type"] == "BELONGS_TO_CATEGORY":
                        categories.add(node["entity_name"])
            for sid in self.manual_steps.get(mid, []):
                for e in self.relationships:
                    if e["source"] == sid:
                        node = self.nodes.get(e["target"])
                        if not node:
                            continue
                        if e["type"] == "REQUIRES_TOOL":
                            tools.add(node["entity_name"])
                        elif e["type"] == "USES_PART":
                            parts.add(node["entity_name"])
            summaries[mid] = {
                "tools": sorted(tools),
                "parts": sorted(parts),
                "components": sorted(components),
                "problems": sorted(problems),
                "categories": sorted(categories),
            }
        return summaries

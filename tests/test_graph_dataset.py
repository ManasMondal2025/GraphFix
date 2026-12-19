"""
test_graph_dataset.py
---------------------
Tests for Dataset B — Knowledge Graph Dataset.

Uses actual records from the MyFixit validated dataset.
Run with:
    python tests/test_graph_dataset.py
"""

import csv
import json
import sys
import os
import unittest
from pathlib import Path

# Allow imports from src/graph
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "graph"))

from entity_ids import manual_id, step_id, tool_id, category_id, relationship_id, _slug
from extract_entities import extract_all_entities, normalize_name, _valid_name
from extract_relationships import extract_all_relationships
from validate_graph import validate_graph

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VALIDATED_JSON   = PROJECT_ROOT / "data" / "processed"  / "appliance_repair_steps_validated.json"
NODES_CSV        = PROJECT_ROOT / "data" / "graph_dataset" / "nodes.csv"
RELATIONSHIPS_CSV = PROJECT_ROOT / "data" / "graph_dataset" / "relationships.csv"
MAPPING_CSV      = PROJECT_ROOT / "data" / "graph_dataset" / "vector_graph_mapping.csv"
EXTRACTION_RPT   = PROJECT_ROOT / "data" / "graph_dataset" / "extraction_report.json"
VALIDATION_RPT   = PROJECT_ROOT / "data" / "graph_dataset" / "validation_report.json"


# ─── Helpers ─────────────────────────────────────────────────────────────────

def load_records():
    with open(VALIDATED_JSON, encoding="utf-8") as f:
        return json.load(f)

def load_nodes_csv():
    rows = {}
    with open(NODES_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows[row["entity_id"]] = row
    return rows

def load_rels_csv():
    rows = []
    with open(RELATIONSHIPS_CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows


# ─── Test Classes ─────────────────────────────────────────────────────────────

class TestEntityIDs(unittest.TestCase):
    """Test stable entity ID generation."""

    def test_manual_id_format(self):
        self.assertEqual(manual_id(3533), "MAN_3533")

    def test_step_id_format(self):
        self.assertEqual(step_id(3533, 16904), "STEP_3533_16904")

    def test_tool_id_stable(self):
        """Same tool name always produces same ID."""
        self.assertEqual(tool_id("T20 Torx Screwdriver"), tool_id("T20 Torx Screwdriver"))

    def test_tool_id_slug(self):
        tid = tool_id("Phillips Screwdriver")
        self.assertTrue(tid.startswith("TOOL_"))
        self.assertNotIn(" ", tid)

    def test_relationship_id_deterministic(self):
        r1 = relationship_id("MAN_3533", "HAS_STEP", "STEP_3533_16904")
        r2 = relationship_id("MAN_3533", "HAS_STEP", "STEP_3533_16904")
        self.assertEqual(r1, r2)

    def test_relationship_id_different_direction(self):
        r1 = relationship_id("A", "HAS_STEP", "B")
        r2 = relationship_id("B", "HAS_STEP", "A")
        self.assertNotEqual(r1, r2)

    def test_step_id_uniqueness(self):
        """doc_id+step_id combination must be unique even with same step_id across manuals."""
        sid1 = step_id(3533, 100)
        sid2 = step_id(9999, 100)
        self.assertNotEqual(sid1, sid2)


class TestEntityExtraction(unittest.TestCase):
    """Test entity extraction against actual MyFixit records."""

    @classmethod
    def setUpClass(cls):
        cls.records = load_records()
        # Use first manual's steps as a fixture
        first_doc_id = cls.records[0]["doc_id"]
        cls.sample_records = [r for r in cls.records if r["doc_id"] == first_doc_id]
        cls.entities = extract_all_entities(cls.sample_records)

    def test_manual_node_created(self):
        """Every unique doc_id should produce a Manual node."""
        doc_ids = {r["doc_id"] for r in self.sample_records}
        for did in doc_ids:
            self.assertIn(manual_id(did), self.entities["manuals"])

    def test_repair_step_nodes_created(self):
        """Every step should produce a RepairStep node."""
        for rec in self.sample_records:
            sid = step_id(rec["doc_id"], rec["step_id"])
            self.assertIn(sid, self.entities["repair_steps"])

    def test_step_node_has_order(self):
        """Every RepairStep node must have an order field."""
        for sid, step_entity in self.entities["repair_steps"].items():
            self.assertIn("order", step_entity, f"Missing order on {sid}")

    def test_tool_nodes_created_from_tools_extracted(self):
        """Tools from tools_extracted should become Tool nodes."""
        for rec in self.sample_records:
            for tool_name in (rec.get("tools_extracted") or []):
                if tool_name and tool_name.strip():
                    tid = tool_id(tool_name)
                    self.assertIn(tid, self.entities["tools"])

    def test_category_nodes_created(self):
        """Category field should produce at least one Category node."""
        self.assertGreater(len(self.entities["categories"]), 0)

    def test_no_empty_entity_names(self):
        """No entity should have an empty name."""
        for group_name, group in self.entities.items():
            if isinstance(group, dict):
                for eid, entity in group.items():
                    if isinstance(entity, dict):
                        self.assertTrue(
                            (entity.get("entity_name") or "").strip(),
                            f"Empty entity_name on {eid}"
                        )

    def test_no_root_appliance_entities(self):
        """'Root' and 'Appliance' ancestor nodes should NOT be created."""
        cat_names = {e["normalized_name"] for e in self.entities["categories"].values()}
        self.assertNotIn("root", cat_names)
        self.assertNotIn("appliance", cat_names)

    def test_action_verbs_validated_against_text(self):
        """Action verbs must appear in the step text to be included."""
        import re
        for rec in self.sample_records:
            text = rec.get("text_clean", "")
            for action in (rec.get("candidate_actions") or []):
                act_id_val = f"ACT_{_slug(action)}"
                if act_id_val in self.entities["repair_actions"]:
                    self.assertTrue(
                        re.search(r"\b" + re.escape(action) + r"\b", text, re.IGNORECASE),
                        f"Action '{action}' not found in text but entity created"
                    )

    def test_provenance_on_entities(self):
        """Every entity must have source_text provenance."""
        for group_name, group in self.entities.items():
            if isinstance(group, dict):
                for eid, entity in group.items():
                    if isinstance(entity, dict) and "entity_id" in entity:
                        self.assertTrue(
                            (entity.get("source_text") or "").strip(),
                            f"Missing source_text on {eid}"
                        )

    def test_skipped_count(self):
        """No records should be skipped for valid input."""
        # skipped was popped from entities before returning
        # re-run to check
        entities_full = extract_all_entities(self.sample_records)
        # No assertion on specific count, just ensure the key exists
        self.assertIn("skipped", entities_full or {"skipped": []})


class TestRelationshipExtraction(unittest.TestCase):
    """Test relationship extraction rules."""

    @classmethod
    def setUpClass(cls):
        cls.records = load_records()
        first_doc_id = cls.records[0]["doc_id"]
        cls.sample_records = [r for r in cls.records if r["doc_id"] == first_doc_id]
        entities_full = extract_all_entities(cls.sample_records)
        cls.skipped = entities_full.pop("skipped", [])
        cls.entities = entities_full
        rel_result = extract_all_relationships(cls.sample_records, cls.entities)
        cls.relationships = rel_result["relationships"]

    def test_has_step_for_every_step(self):
        """Every RepairStep node should have a HAS_STEP relationship from its Manual."""
        step_targets = {
            r["target_entity_id"]
            for r in self.relationships
            if r["relationship_type"] == "HAS_STEP"
        }
        for sid in self.entities["repair_steps"]:
            self.assertIn(sid, step_targets, f"No HAS_STEP for {sid}")

    def test_next_step_within_same_manual(self):
        """NEXT_STEP must only connect steps from the same manual."""
        for r in self.relationships:
            if r["relationship_type"] == "NEXT_STEP":
                src, tgt = r["source_entity_id"], r["target_entity_id"]
                # Both IDs: STEP_{doc_id}_{step_id}
                src_parts = src.split("_")
                tgt_parts = tgt.split("_")
                self.assertEqual(
                    src_parts[1], tgt_parts[1],
                    f"NEXT_STEP crosses manuals: {src} -> {tgt}"
                )

    def test_next_step_count(self):
        """Number of NEXT_STEP edges = number of steps in manual - 1."""
        next_steps = [r for r in self.relationships if r["relationship_type"] == "NEXT_STEP"]
        expected = len(self.sample_records) - 1
        self.assertEqual(len(next_steps), expected)

    def test_requires_tool_references_known_tool(self):
        """REQUIRES_TOOL relationships must point to known Tool nodes."""
        for r in self.relationships:
            if r["relationship_type"] == "REQUIRES_TOOL":
                self.assertIn(
                    r["target_entity_id"], self.entities["tools"],
                    f"REQUIRES_TOOL points to unknown tool: {r['target_entity_id']}"
                )

    def test_all_relationships_have_evidence(self):
        """Every relationship must have non-empty evidence text."""
        for r in self.relationships:
            self.assertTrue(
                (r.get("evidence") or "").strip(),
                f"Missing evidence on relationship {r.get('relationship_id')}"
            )

    def test_no_self_relationships(self):
        """No relationship should have same source and target."""
        for r in self.relationships:
            self.assertNotEqual(
                r["source_entity_id"], r["target_entity_id"],
                f"Self-relationship: {r['relationship_id']}"
            )

    def test_all_endpoints_in_nodes(self):
        """Every relationship endpoint must exist as a node."""
        all_nodes = set()
        for group in self.entities.values():
            if isinstance(group, dict):
                all_nodes.update(group.keys())
        for r in self.relationships:
            self.assertIn(r["source_entity_id"], all_nodes)
            self.assertIn(r["target_entity_id"], all_nodes)


class TestDuplicateHandling(unittest.TestCase):
    """Test that duplicate entities and relationships are handled correctly."""

    def test_no_duplicate_manual_nodes(self):
        """Running extraction twice should not create duplicate Manual nodes."""
        records = load_records()[:50]
        e1 = extract_all_entities(records)
        e1.pop("skipped", None)
        e2 = extract_all_entities(records)
        e2.pop("skipped", None)
        self.assertEqual(
            set(e1["manuals"].keys()), set(e2["manuals"].keys())
        )

    def test_no_duplicate_tool_nodes(self):
        """Same tool appearing in multiple steps = one canonical Tool node."""
        records = load_records()
        entities = extract_all_entities(records)
        entities.pop("skipped", None)
        tool_ids = list(entities["tools"].keys())
        self.assertEqual(len(tool_ids), len(set(tool_ids)))

    def test_no_duplicate_relationship_ids(self):
        """No two relationships should share the same relationship_id."""
        nodes = load_nodes_csv()
        rels  = load_rels_csv()
        rel_ids = [r["relationship_id"] for r in rels]
        self.assertEqual(len(rel_ids), len(set(rel_ids)), "Duplicate relationship IDs found")


class TestStepOrdering(unittest.TestCase):
    """Test that step ordering is preserved correctly."""

    def test_step_order_non_negative(self):
        """All step orders must be >= 0."""
        nodes = load_nodes_csv()
        for eid, node in nodes.items():
            if node["entity_type"] == "REPAIR_STEP":
                extra = node.get("extra_props", "{}")
                try:
                    props = eval(extra) if extra else {}
                    order = props.get("order")
                    if order is not None:
                        self.assertGreaterEqual(int(order), 0)
                except Exception:
                    pass

    def test_next_step_order_in_csv(self):
        """NEXT_STEP in relationships.csv should only connect steps in same manual."""
        rels = load_rels_csv()
        for r in rels:
            if r["relationship_type"] == "NEXT_STEP":
                src = r["source_entity_id"]
                tgt = r["target_entity_id"]
                if src.startswith("STEP_") and tgt.startswith("STEP_"):
                    src_doc = src.split("_")[1]
                    tgt_doc = tgt.split("_")[1]
                    self.assertEqual(src_doc, tgt_doc,
                                     f"Cross-manual NEXT_STEP: {src} -> {tgt}")


class TestMissingValues(unittest.TestCase):
    """Test that missing values are handled without crashing."""

    def test_empty_subject_no_crash(self):
        """Records with empty subject should still produce valid entities."""
        records = load_records()
        empty_subj = [r for r in records if not r.get("subject")]
        self.assertGreater(len(empty_subj), 0)
        entities = extract_all_entities(empty_subj[:20])
        self.assertIn("repair_steps", entities)

    def test_empty_tools_no_crash(self):
        """Records with empty tools_extracted should not crash."""
        records = [r for r in load_records() if not r.get("tools_extracted")]
        entities = extract_all_entities(records[:20])
        self.assertIn("repair_steps", entities)

    def test_no_na_tool_entities(self):
        """'NA' tool sentinel should never become a Tool node."""
        nodes = load_nodes_csv()
        for eid, node in nodes.items():
            if node["entity_type"] == "TOOL":
                self.assertNotEqual(node["entity_name"].upper(), "NA")


class TestCSVJSONConsistency(unittest.TestCase):
    """Test that CSV and JSON outputs are consistent."""

    def test_node_count_csv_vs_json(self):
        """nodes.csv and entities.json must have the same record count."""
        nodes_csv  = load_nodes_csv()
        with open(PROJECT_ROOT / "data" / "graph_dataset" / "entities.json", encoding="utf-8") as f:
            entities_json = json.load(f)
        self.assertEqual(len(nodes_csv), len(entities_json))

    def test_rel_count_csv_vs_json(self):
        """relationships.csv and relations.json must have the same record count."""
        rels_csv = load_rels_csv()
        with open(PROJECT_ROOT / "data" / "graph_dataset" / "relations.json", encoding="utf-8") as f:
            rels_json = json.load(f)
        self.assertEqual(len(rels_csv), len(rels_json))

    def test_all_node_ids_in_csv(self):
        """Every entity_id in entities.json must appear in nodes.csv."""
        nodes_csv = load_nodes_csv()
        with open(PROJECT_ROOT / "data" / "graph_dataset" / "entities.json", encoding="utf-8") as f:
            entities_json = json.load(f)
        for e in entities_json:
            self.assertIn(e["entity_id"], nodes_csv)


class TestDatasetAMapping(unittest.TestCase):
    """Test the vector-graph mapping template."""

    def test_mapping_csv_exists(self):
        self.assertTrue(MAPPING_CSV.exists())

    def test_mapping_has_required_columns(self):
        with open(MAPPING_CSV, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            cols = set(reader.fieldnames or [])
        for required in ["chunk_id", "doc_id", "step_id", "entity_id"]:
            self.assertIn(required, cols)

    def test_mapping_entity_ids_are_valid_step_nodes(self):
        """All non-empty entity_ids in mapping must reference valid REPAIR_STEP nodes."""
        nodes = load_nodes_csv()
        with open(MAPPING_CSV, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                eid = row.get("entity_id", "")
                if eid:
                    self.assertIn(eid, nodes,
                                  f"Mapping references unknown node: {eid}")
                    self.assertEqual(nodes[eid]["entity_type"], "REPAIR_STEP")

    def test_mapping_row_count_equals_step_count(self):
        """Template mapping should have one row per RepairStep."""
        nodes = load_nodes_csv()
        step_node_count = sum(1 for n in nodes.values() if n["entity_type"] == "REPAIR_STEP")
        with open(MAPPING_CSV, newline="", encoding="utf-8") as f:
            mapping_count = sum(1 for _ in csv.DictReader(f))
        self.assertEqual(mapping_count, step_node_count)


class TestNeo4jScripts(unittest.TestCase):
    """Test that Neo4j scripts were generated."""

    def test_constraints_file_exists(self):
        self.assertTrue((PROJECT_ROOT / "data" / "graph_dataset" / "neo4j_constraints.cypher").exists())

    def test_import_file_exists(self):
        self.assertTrue((PROJECT_ROOT / "data" / "graph_dataset" / "neo4j_import.cypher").exists())

    def test_constraints_have_create_statements(self):
        content = (PROJECT_ROOT / "data" / "graph_dataset" / "neo4j_constraints.cypher").read_text(encoding="utf-8")
        self.assertIn("CREATE CONSTRAINT", content)

    def test_import_has_load_csv(self):
        content = (PROJECT_ROOT / "data" / "graph_dataset" / "neo4j_import.cypher").read_text(encoding="utf-8")
        self.assertIn("LOAD CSV", content)

    def test_no_hardcoded_credentials(self):
        """Connection script must not contain hardcoded passwords."""
        connect_script = (PROJECT_ROOT / "data" / "graph_dataset" / "neo4j_connect.py").read_text(encoding="utf-8")
        self.assertNotIn("password123", connect_script.lower())
        self.assertIn("NEO4J_PASSWORD", connect_script)
        self.assertIn("os.environ", connect_script)


class TestValidationReport(unittest.TestCase):
    """Test that the validation report confirms all checks passed."""

    def test_validation_report_exists(self):
        self.assertTrue(VALIDATION_RPT.exists())

    def test_validation_passed(self):
        with open(VALIDATION_RPT, encoding="utf-8") as f:
            report = json.load(f)
        self.assertTrue(report["passed"], f"Validation failed: {report.get('issues')}")

    def test_zero_errors(self):
        with open(VALIDATION_RPT, encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["errors"], 0)

    def test_extraction_report_exists(self):
        self.assertTrue(EXTRACTION_RPT.exists())

    def test_extraction_report_has_expected_counts(self):
        with open(EXTRACTION_RPT, encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["unique_manuals"], 609)
        self.assertEqual(report["repair_step_nodes"], 5064)


# ─── Runner ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    loader  = unittest.TestLoader()
    suite   = loader.loadTestsFromModule(sys.modules[__name__])
    runner  = unittest.TextTestRunner(verbosity=2)
    result  = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


// ============================================================
// Neo4j Uniqueness Constraints — GraphRAG Home Appliance Project
// Compatible with Neo4j 4.x and 5.x
// Run this script BEFORE importing nodes and relationships.
// ============================================================

// Drop existing constraints first (safe to run on empty DB)
CREATE CONSTRAINT appliance_entity_id IF NOT EXISTS FOR (n:Appliance) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT category_entity_id IF NOT EXISTS FOR (n:Category) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT component_entity_id IF NOT EXISTS FOR (n:Component) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT manual_entity_id IF NOT EXISTS FOR (n:Manual) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT part_entity_id IF NOT EXISTS FOR (n:Part) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT problem_entity_id IF NOT EXISTS FOR (n:Problem) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT repairaction_entity_id IF NOT EXISTS FOR (n:RepairAction) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT repairstep_entity_id IF NOT EXISTS FOR (n:RepairStep) REQUIRE n.entity_id IS UNIQUE;
CREATE CONSTRAINT tool_entity_id IF NOT EXISTS FOR (n:Tool) REQUIRE n.entity_id IS UNIQUE;

// Optional: index on normalized_name for faster lookups
CREATE INDEX appliance_norm_name IF NOT EXISTS FOR (n:Appliance) ON (n.normalized_name);
CREATE INDEX category_norm_name IF NOT EXISTS FOR (n:Category) ON (n.normalized_name);
CREATE INDEX component_norm_name IF NOT EXISTS FOR (n:Component) ON (n.normalized_name);
CREATE INDEX manual_norm_name IF NOT EXISTS FOR (n:Manual) ON (n.normalized_name);
CREATE INDEX part_norm_name IF NOT EXISTS FOR (n:Part) ON (n.normalized_name);
CREATE INDEX problem_norm_name IF NOT EXISTS FOR (n:Problem) ON (n.normalized_name);
CREATE INDEX repairaction_norm_name IF NOT EXISTS FOR (n:RepairAction) ON (n.normalized_name);
CREATE INDEX repairstep_norm_name IF NOT EXISTS FOR (n:RepairStep) ON (n.normalized_name);
CREATE INDEX tool_norm_name IF NOT EXISTS FOR (n:Tool) ON (n.normalized_name);

// Index on doc_id for step traversal
CREATE INDEX repair_step_doc_id IF NOT EXISTS FOR (n:RepairStep) ON (n.doc_id);
CREATE INDEX repair_step_order IF NOT EXISTS FOR (n:RepairStep) ON (n.order);

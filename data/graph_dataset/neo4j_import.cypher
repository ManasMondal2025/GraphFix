// ============================================================
// Neo4j LOAD CSV Import Script — GraphRAG Home Appliance Project
// ============================================================
//
// BEFORE RUNNING:
// 1. Copy nodes.csv      -> /var/lib/neo4j/import/nodes.csv
// 2. Copy relationships.csv -> /var/lib/neo4j/import/relationships.csv
// 3. Run neo4j_constraints.cypher first.
// 4. Then run this script in Neo4j Browser or cypher-shell.
//
// Neo4j version: 4.x / 5.x (LOAD CSV syntax is compatible with both)
// ============================================================

// ── STEP 1: Import nodes ──────────────────────────────────────────────

// Import Appliance nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'APPLIANCE'
MERGE (n:Appliance {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Category nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'CATEGORY'
MERGE (n:Category {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Component nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'COMPONENT'
MERGE (n:Component {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Manual nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'MANUAL'
MERGE (n:Manual {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Part nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'PART'
MERGE (n:Part {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Problem nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'PROBLEM'
MERGE (n:Problem {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import RepairAction nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'REPAIR_ACTION'
MERGE (n:RepairAction {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import RepairStep nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'REPAIR_STEP'
MERGE (n:RepairStep {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// Import Tool nodes
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = 'TOOL'
MERGE (n:Tool {entity_id: row.entity_id})
SET n.entity_name      = row.entity_name,
    n.normalized_name  = row.normalized_name,
    n.doc_id           = toIntegerOrNull(row.doc_id),
    n.step_id          = toIntegerOrNull(row.step_id),
    n.url              = row.url,
    n.source_text      = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence       = toFloatOrNull(row.confidence),
    n.occurrence_count = toIntegerOrNull(row.occurrence_count);

// ── STEP 2: Import relationships ─────────────────────────────────────

// Import BELONGS_TO_CATEGORY relationships (Manual -> Category)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'BELONGS_TO_CATEGORY'
MATCH (src:Manual {entity_id: row.source_entity_id})
MATCH (tgt:Category {entity_id: row.target_entity_id})
MERGE (src)-[r:BELONGS_TO_CATEGORY {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import HAS_COMPONENT relationships (Manual -> Component)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'HAS_COMPONENT'
MATCH (src:Manual {entity_id: row.source_entity_id})
MATCH (tgt:Component {entity_id: row.target_entity_id})
MERGE (src)-[r:HAS_COMPONENT {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import HAS_PROBLEM relationships (Manual -> Problem)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'HAS_PROBLEM'
MATCH (src:Manual {entity_id: row.source_entity_id})
MATCH (tgt:Problem {entity_id: row.target_entity_id})
MERGE (src)-[r:HAS_PROBLEM {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import HAS_STEP relationships (Manual -> RepairStep)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'HAS_STEP'
MATCH (src:Manual {entity_id: row.source_entity_id})
MATCH (tgt:RepairStep {entity_id: row.target_entity_id})
MERGE (src)-[r:HAS_STEP {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import NEXT_STEP relationships (RepairStep -> RepairStep)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'NEXT_STEP'
MATCH (src:RepairStep {entity_id: row.source_entity_id})
MATCH (tgt:RepairStep {entity_id: row.target_entity_id})
MERGE (src)-[r:NEXT_STEP {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import PART_OF_MANUAL relationships (RepairStep -> Manual)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'PART_OF_MANUAL'
MATCH (src:RepairStep {entity_id: row.source_entity_id})
MATCH (tgt:Manual {entity_id: row.target_entity_id})
MERGE (src)-[r:PART_OF_MANUAL {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import REPAIRED_BY relationships (RepairStep -> RepairAction)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'REPAIRED_BY'
MATCH (src:RepairStep {entity_id: row.source_entity_id})
MATCH (tgt:RepairAction {entity_id: row.target_entity_id})
MERGE (src)-[r:REPAIRED_BY {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import REQUIRES_TOOL relationships (RepairStep -> Tool)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'REQUIRES_TOOL'
MATCH (src:RepairStep {entity_id: row.source_entity_id})
MATCH (tgt:Tool {entity_id: row.target_entity_id})
MERGE (src)-[r:REQUIRES_TOOL {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// Import USES_PART relationships (RepairStep -> Part)
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = 'USES_PART'
MATCH (src:RepairStep {entity_id: row.source_entity_id})
MATCH (tgt:Part {entity_id: row.target_entity_id})
MERGE (src)-[r:USES_PART {relationship_id: row.relationship_id}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence);

// ── STEP 3: Verify ───────────────────────────────────────────────────
MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count ORDER BY count DESC;
MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC;

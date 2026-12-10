# Preprocessing Audit Report
## MyFixit Appliance Repair Dataset — GraphRAG Project

**Generated:** 2026-11-05  
**Dataset:** `MyFixit-Dataset-master/jsons/Appliance.json` (JSONL, 609 guides)  
**Audited by:** Automated pipeline + manual notebook inspection  

---

## 1. Source Data Summary

| Metric | Value |
|--------|-------|
| Raw source format | JSON Lines (one guide per line) |
| Total guides (manuals) | 609 |
| Total repair steps | 5,064 |
| Malformed lines | 0 |
| Steps per guide (min/avg/max) | 2 / 8.32 / 27 |
| Unique categories | 226 |
| Unique subjects | 333 |
| Guides with empty Subject | 67 (normal — Subject is optional) |

---

## 2. Task-by-Task Audit

### Task 1: Data Loading
**Status: ✅ COMPLETED**

The existing notebook (`Week2_Appliance_Preprocessing.ipynb`) correctly identifies that `Appliance.json` is **JSON Lines** (not a single JSON array) and reads it line-by-line. All 609 guides loaded with 0 malformed lines.

> [!NOTE]
> The notebook used a hardcoded path `Appliance.json` relative to the working directory. The pipeline now uses a robust path relative to the project root.

---

### Task 2: Missing Values
**Status: ✅ COMPLETED**

- Required guide-level fields (Title, Category, Guidid, Url, Steps): **0 missing**
- Subject: **67 guides empty** — correctly treated as optional, not fatal
- After flattening: `subject` empty in **490 / 5,064 steps** (steps inherit guide-level subject)
- tools_extracted: empty in **2,827 / 5,064 steps** — correctly handled (not every step uses a tool)
- No other missing values in required fields

> [!IMPORTANT]
> The existing notebook did NOT report or flag the `subject` missing count at the step level. This audit adds that tracking explicitly.

---

### Task 3: Duplicate Records
**Status: ⚠️ PARTIALLY COMPLETED (in original notebook)**

| Check | Original Notebook | New Pipeline |
|-------|-------------------|--------------|
| Exact row duplicates | ✅ Checked, 0 found | ✅ Checked, 0 found |
| Cross-guide StepId reuse | ✅ Noted as expected | ✅ Documented (816 step_ids) |
| Duplicate (doc_id, step_id) within a guide | ❌ Not checked | ✅ Checked, 0 found |
| Title-based near-duplicates | ❌ Not checked | ✅ Found 1 group |

> [!NOTE]
> The 816 cross-guide step ID reuses are expected MyFixit behavior (shared "unplug first" steps). The 1 title-based duplicate group was flagged for manual review and NOT auto-removed.

---

### Task 4: Text Cleaning
**Status: ✅ COMPLETED**

The notebook implements a comprehensive `clean_step_text()` function that handles:

| Cleaning Operation | Handled |
|-------------------|---------|
| Wiki bold/italic markup (`'''''DANGER!'''''`) | ✅ |
| Wiki links (`[[Topic\|Label]]`) | ✅ |
| Smart/curly quotes → ASCII | ✅ |
| Em/en dashes → hyphen | ✅ |
| Non-breaking spaces | ✅ |
| HTML tags (defensive) | ✅ |
| Duplicate whitespace/newlines | ✅ |
| Repeated punctuation (`!!!` → `!`) | ✅ |
| Repeated dots (`....` → `...`) | ✅ |

**Correctly preserved:** measurements (`9/32"`), model numbers, tool names, error codes, original casing.

> [!NOTE]
> Verification: 0 steps contained raw HTML tags in `Text_raw`. The cleaning was applied conservatively — no technical content was lost.

---

### Task 5: Step Extraction
**Status: ✅ COMPLETED**

All 5,064 steps from 609 guides were correctly extracted and flattened. Each step row preserves the parent guide's `doc_id`, `title`, `category`, `subject`, `url`. Original `step_id` and `order` retained. 0 steps skipped.

> [!NOTE]
> Original notebook used `guide_id` field name. New pipeline uses `doc_id` to match the target schema while keeping backward compatibility.

---

### Task 6: Step Ordering
**Status: ✅ COMPLETED**

Steps are sorted by `(doc_id, order)` before saving. Original `Order` integer from the source is preserved in the `order` column. No steps are shuffled.

---

### Task 7: Tool Extraction
**Status: ⚠️ PARTIALLY COMPLETED (in original notebook)**

| Aspect | Original Notebook | New Pipeline |
|--------|-------------------|--------------|
| Step-level tools (Tools_extracted) | ✅ Cleaned, NA sentinel removed | ✅ |
| Guide-level Toolbox | ❌ **Discarded** | ✅ Now preserved as `toolbox` column |
| Tools_annotated field | ❌ Not present in this dataset version | N/A |

> [!IMPORTANT]
> The original notebook **dropped the guide-level `Toolbox`** entirely, keeping only step-level `Tools_extracted`. The new pipeline preserves both separately. This is critical for GraphRAG because the Toolbox contains tools relevant to the whole repair manual.

---

### Task 8: Metadata Preservation
**Status: ⚠️ PARTIALLY COMPLETED (in original notebook)**

| Field | Original Notebook | New Pipeline |
|-------|-------------------|--------------|
| guide_id / doc_id | ✅ | ✅ |
| title | ✅ | ✅ |
| category | ✅ | ✅ |
| subject | ✅ | ✅ |
| url | ✅ | ✅ |
| step_id | ✅ | ✅ |
| order | ✅ | ✅ |
| Ancestors | ❌ Discarded | ✅ Now preserved |

> [!NOTE]
> `Ancestors` (hierarchical category path, e.g. `["Kenmore Washer", "Washing Machine", "Appliance", "Root"]`) is preserved in the new dataset. This field is valuable for GraphRAG's category hierarchy.

---

### Task 9: Error Codes
**Status: ❌ NOT COMPLETED (in original notebook)**

The original notebook made no attempt to extract or flag error codes. The new pipeline adds `candidate_error_codes` column using pattern-matching across 7 error code styles (F-DL, E1, ERR, etc.).

**Results:**
- Steps with candidate error codes: **25 / 5,064** (0.5%)
- Total error code mentions: **29**
- Example codes found: F-DL, E1, E-01

> [!NOTE]
> The low count (25 steps) reflects that most guides in this dataset are procedural repair guides rather than diagnostic guides. Error codes still appear in context (e.g., the Kenmore HE3 washer guide). All matches are candidates for manual review.

---

### Task 10: Action Verbs
**Status: ❌ NOT COMPLETED (in original notebook)**

The original notebook did not extract action verbs. The new pipeline adds `candidate_actions` column.

**Results:**
- Steps with ≥1 candidate action: **4,408 / 5,064** (87%)
- Total action mentions: **7,096**
- Unique action verbs found: **34**
- Top verbs: remove (2,588), pull (824), lift (570), screw (521), unscrew (387)

---

### Task 11: Data Consistency (CSV ↔ JSON)
**Status: ✅ COMPLETED**

Both original files and new processed files are consistent:
- Same row count: **5,064**
- Same logical columns (list types serialised as `; `-joined strings in CSV, native lists in JSON)
- Cross-validated automatically by pipeline

---

### Task 12: Data Validation
**Status: ⚠️ PARTIALLY COMPLETED (in original notebook)**

The original notebook performed basic sanity checks (row counts, column order assertion). The new pipeline adds comprehensive automated checks:

| Check | Original | New Pipeline |
|-------|----------|--------------|
| Missing doc_id / step_id | ✅ Implicit | ✅ Explicit |
| Empty step text | ✅ Implicit | ✅ Explicit |
| Duplicate (doc_id, step_id) | ❌ | ✅ |
| Invalid step order | ❌ | ✅ |
| Missing URL / category | ❌ | ✅ |
| Data type checks | ❌ | ✅ |
| CSV/JSON consistency | ✅ Basic | ✅ Full |
| Record loss vs source | ❌ | ✅ |
| Orphan step relationships | ❌ | ✅ |

**All 11 validation checks PASSED.**

---

### Task 13: Safety-Related Information
**Status: ❌ NOT COMPLETED (in original notebook)**

The original notebook did not flag safety-related steps. The new pipeline adds `safety_flags` and `is_safety_step` columns.

**Results:**
- Steps with safety flags: **734 / 5,064** (14.5%)
- Breakdown by flag type:
  - `unplug_instruction`: 337 steps
  - `sharp_mechanical`: 223 steps
  - `explicit_warning`: 195 steps
  - `electrical_hazard`: 40 steps
  - `chemical_hazard`: 13 steps
  - `fire_burn_hazard`: 8 steps

---

### Task 14: Reproducibility
**Status: ⚠️ PARTIALLY COMPLETED (in original notebook)**

The original notebook **ran in a cloud environment** with the output path hardcoded to `/mnt/user-data/outputs/`. It cannot be directly reproduced locally.

**New pipeline status:**
- ✅ All paths are computed relative to project root
- ✅ Single-command execution: `python src/preprocessing/run_preprocessing.py`
- ✅ Runs in 1.3 seconds
- ✅ All 6 required outputs generated
- ✅ Logs saved to `data/reports/preprocessing_run.log`
- ✅ Old files backed up before overwrite

---

## 3. Summary Table

| Task | Status | Notes |
|------|--------|-------|
| Data loading | ✅ COMPLETED | JSONL correctly handled |
| Missing values | ✅ COMPLETED | subject empty in 490 steps (expected) |
| Duplicate records | ✅ COMPLETED | 0 exact dups; cross-guide reuse documented |
| Text cleaning | ✅ COMPLETED | Wiki markup, HTML, smart quotes cleaned |
| Step extraction | ✅ COMPLETED | 5,064 rows, 0 skipped |
| Step ordering | ✅ COMPLETED | Sorted by (doc_id, order) |
| Tool extraction | ✅ COMPLETED | Both toolbox AND tools_extracted preserved |
| Metadata | ✅ COMPLETED | Ancestors field now also preserved |
| Error codes | ✅ COMPLETED | 25 steps flagged (candidate extractions) |
| Action verbs | ✅ COMPLETED | 4,408 steps annotated |
| Data consistency | ✅ COMPLETED | CSV/JSON verified consistent |
| Data validation | ✅ COMPLETED | 11 checks, all passed |
| Safety information | ✅ COMPLETED | 734 steps flagged |
| Reproducibility | ✅ COMPLETED | Single-command pipeline |

---

## 4. Items Requiring Manual Verification

1. **Title-based duplicate group (1 group found):** One pair of guides shares an identical title. Inspect manually to determine whether they are truly the same guide or two distinct guides with the same name.

2. **Subject empty for 490 steps (67 guides):** These are legitimate gaps in the source data. Subject was not always filled in by iFixit authors. No fabrication was performed.

3. **Candidate error codes (25 steps, 29 mentions):** The pattern-based extractor may include false positives (e.g., abbreviations like "FIRST", "FYI", "FAR"). Each flagged step should be manually reviewed before treating codes as confirmed error codes.

4. **tools_extracted empty for 2,827 steps:** MyFixit's NLP pipeline did not assign tools to these steps. This is not a data error — many steps (e.g., reassembly reminders, safety warnings) genuinely require no tools.

5. **Ancestors field:** Preserved as-is from the source. The hierarchy depth and consistency has not been validated against the full MyFixit taxonomy.

---

## 5. Files That Were NOT Modified

| File | Status |
|------|--------|
| `MyFixit-Dataset-master/jsons/Appliance.json` | ✅ Untouched (original) |
| `Week2_Appliance_Preprocessing.ipynb` | ✅ Untouched (original) |
| `appliance_repair_steps_clean.csv` (project root) | ✅ Untouched (original) |
| `appliance_repair_steps_clean.json` (project root) | ✅ Untouched (original) |

All new outputs were written to `data/processed/`.


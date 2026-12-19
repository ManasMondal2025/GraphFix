"""Catalog identity and separately reviewed cross-model compatibility records."""
import json
from pathlib import Path
from typing import Literal

from pydantic import Field
from src.conversation.rules import StrictModel, Source, normalized, source_matches

CATALOG = Path(__file__).resolve().parents[2] / 'data/diagnostic/compatibility.json'


class CompatibilityRecord(StrictModel):
    id: str
    version: int = Field(ge=1)
    status: Literal['draft', 'pending_expert_review', 'approved', 'rejected', 'deprecated']
    requested_model: str
    manual_model: str
    reviewer: str = ''
    reviewed_at: str = ''
    review_notes: str = ''
    source: Source


def load_compatibility() -> list[CompatibilityRecord]:
    data = json.loads(CATALOG.read_text(encoding='utf-8'))
    if data['schema_version'] != 1:
        raise ValueError('Unsupported compatibility schema')
    rows = [CompatibilityRecord.model_validate(r) for r in data['records']]
    if len({r.id for r in rows}) != len(rows):
        raise ValueError('Duplicate compatibility ID')
    return rows


def verified_record(model: str, top_hit: dict, metadata: dict) -> dict | None:
    try:
        records = load_compatibility()
    except (ValueError, TypeError, KeyError, OSError):
        return None
    evidence = [{**h, 'text': h.get('text_clean', h.get('text', ''))} for h in metadata.values()]
    for record in records:
        if (record.status == 'approved' and record.reviewer.strip() and record.reviewed_at.strip()
                and record.review_notes.strip()
                and normalized(model) == normalized(record.requested_model)
                and normalized(top_hit.get('category', '')) == normalized(record.manual_model)
                and str(top_hit.get('doc_id')) == record.source.doc_id
                and source_matches(record.source, evidence)):
            return record.model_dump()
    return None


def compatible_documents(model: str, metadata: dict) -> set[str]:
    """Expand retrieval only to documents justified by approved source records."""
    try:
        records = load_compatibility()
    except (ValueError, TypeError, KeyError, OSError):
        return set()
    targets = {r.source.doc_id for r in records if r.status == 'approved'
               and normalized(r.requested_model) == normalized(model)}
    representatives = {str(h['doc_id']): h for h in metadata.values() if str(h['doc_id']) in targets}
    return {doc for doc, hit in representatives.items() if verified_record(model, hit, metadata)}

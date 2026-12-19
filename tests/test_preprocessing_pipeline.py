"""Exercise the original raw-data path without overwriting exported artifacts."""
import json
import logging

from src.preprocessing import run_preprocessing as pipeline
from src.vector.chunk_text import build_chunks


def test_raw_data_preprocessing_preserves_existing_step_identity_and_text():
    log = logging.getLogger('preprocessing-test')
    guides, profile = pipeline.step1_load(log)
    frame, skipped_guides, skipped_steps = pipeline.step2_extract(guides, log)
    frame, duplicates = pipeline.step3_deduplicate(frame, guides, log)
    frame = pipeline.step4_annotate(frame, log)
    saved = json.loads(pipeline.VALIDATED_JSON.read_text(encoding='utf-8'))
    expected = {(r['doc_id'], r['step_id']): (r['order'], r['text_clean'], r['url']) for r in saved}
    actual = {(r['doc_id'], r['step_id']): (r['order'], r['text_clean'], r['url'])
              for r in frame.to_dict('records')}
    assert actual == expected
    assert len(actual) == 5064
    assert len({r['doc_id'] for r in saved}) == 609
    assert not skipped_guides and not skipped_steps
    assert not duplicates['step_key_duplicates']


def test_chunking_keeps_ids_source_order_and_provenance():
    chunks = build_chunks(pipeline.VALIDATED_JSON)
    assert len(chunks) == 5064
    assert len({c['chunk_id'] for c in chunks}) == len(chunks)
    assert all(c['source_url'] and c['text_clean'] for c in chunks)
    assert any(c['tools'] for c in chunks)
    assert any(c['actions'] for c in chunks)

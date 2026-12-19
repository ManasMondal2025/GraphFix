from src.retrieval.local_graph import LocalGraph
from src.retrieval.hybrid import HybridRetriever
from src.retrieval.traversal import traverse
from test_hybrid_retrieval import FixedEncoder


def test_trace_contains_real_edges_and_multiple_depths():
    graph = LocalGraph()
    retriever = HybridRetriever(graph=graph, model=FixedEncoder())
    hits = retriever.search('Roomba 4100 air filter dust', mode='tiered_graph', model='iRobot Roomba 4100')
    assert hits
    trace = hits[0]['retrieval_trace']
    assert trace['scope_status'] == 'model_filtered'
    assert trace['edges']
    assert max(n['depth'] for n in trace['nodes']) >= 2
    exported = {(e['source'], e['type'], e['target']) for e in graph.relationships}
    assert all((e['source'], e['type'], e['target']) in exported for e in trace['edges'])
    assert len(trace['nodes']) <= 120 and len(trace['edges']) <= 240
    assert all(h['category'] == 'iRobot Roomba 4100' for h in hits)
    assert not retriever.search('Roomba air filter', mode='tiered_graph', model='Unknown X99999')


def test_budget_cycle_and_no_shared_entity_escape():
    edges = [dict(source='a', target='b', type='X'), dict(source='b', target='c', type='X'),
             dict(source='c', target='a', type='X')]
    trace = traverse(edges, ['a'], max_nodes=2, max_edges=1)
    assert len(trace['nodes']) == 2 and len(trace['edges']) == 1 and trace['truncated']
    graph = LocalGraph()
    scoped = graph.scoped_edges(['MAN_3936'])
    allowed = {'MAN_3936', *graph.manual_steps['MAN_3936']}
    assert all(e['source'] in allowed for e in scoped)

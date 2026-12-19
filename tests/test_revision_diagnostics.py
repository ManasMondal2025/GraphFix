from src.conversation.diagnostic import update_graph, component_vocabulary
from src.generation.safety import assess_safety
from test_diagnostic_workflow import HIT


def test_vocabulary_loaded_from_existing_graph():
    names=component_vocabulary()
    assert 'belt' in names
    assert len(names)>13


def test_negated_damage_does_not_support_failure(approved_rule):
    case={'case_id':'negation','appliance':'washer','model':'Washer W100',
          'primary_symptom':'not spinning','observations':['The belt is not damaged.']}
    graph=update_graph(case,[HIT],{'status':'ready'},assess_safety(''))
    assert any(e['type']=='CONTRADICTS_HYPOTHESIS' for e in graph['edges'])
    assert not any(e['type']=='SUPPORTS_HYPOTHESIS' for e in graph['edges'])


def test_uncertain_report_is_not_physical_evidence(approved_rule):
    case={'case_id':'uncertain','appliance':'washer','model':'Washer W100',
          'primary_symptom':'not spinning','observations':['Maybe the belt is broken.']}
    graph=update_graph(case,[HIT],{'status':'ready'},assess_safety(''))
    assert not any(e['type']=='SUPPORTS_HYPOTHESIS' for e in graph['edges'])
    assert not any(n['type']=='FaultHypothesis' for n in graph['nodes'])



def test_compatibility_does_not_generalize_model_numbers():
    from src.generation.guardrails import model_compatibility
    metadata={'step':HIT}
    assert model_compatibility('Washer W100',HIT,metadata)['status']=='exact_model_match'
    assert model_compatibility('Washer W101',HIT,metadata)['status']=='unsupported_model'
    assert model_compatibility('',HIT,metadata)['status']=='missing_identification'
    assert not model_compatibility('Washer W101',HIT,metadata)['verified_compatible']

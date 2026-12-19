import json
from types import SimpleNamespace

import httpx
import pytest

from src.generation.answer import _completion, AnswerGenerationError
from src.generation.provider import GROQ_CHAT_URL, provider_config, public_error


def test_groq_url_key_model_and_close(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'fake-key')
    captured = {}

    def respond(request):
        captured['url'] = str(request.url)
        captured['auth'] = request.headers.get('authorization')
        captured['body'] = json.loads(request.content)
        return httpx.Response(200, json={'choices': [{'message': {'content': '{}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        assert _completion([], provider='groq', model='configured-model', http_client=transport) == '{}'
    assert captured['url'] == GROQ_CHAT_URL
    assert captured['auth'] == 'Bearer fake-key'
    assert captured['body']['model'] == 'configured-model'


def test_missing_key(monkeypatch):
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    monkeypatch.setenv('LLM_PROVIDER', 'groq')
    assert not provider_config()['configured']
    with pytest.raises(AnswerGenerationError, match='GROQ_API_KEY'):
        _completion([], provider='groq', model='test')


@pytest.mark.parametrize('code,expected', [(401, 'authentication_failed'), (429, 'rate_limited'),
                                         (404, 'model_unavailable'), (403, 'model_unavailable')])
def test_cloud_errors_sanitized(monkeypatch, code, expected):
    monkeypatch.setenv('GROQ_API_KEY', 'fake')

    def respond(request):
        return httpx.Response(code, json={'error': {'message': 'secret must not escape'}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        with pytest.raises(Exception) as exc:
            _completion([], provider='groq', model='test', http_client=transport)
    status, message = public_error(exc.value)
    assert status == expected
    assert 'secret' not in message


def test_timeout(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'fake')

    def respond(request):
        raise httpx.ReadTimeout('secret', request=request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        with pytest.raises(Exception) as exc:
            _completion([], provider='groq', model='test', http_client=transport)
    assert public_error(exc.value)[0] == 'llm_timeout'


def test_valid_groq_response(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'fake')
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={'id': 'mock', 'object': 'chat.completion', 'created': 0,
            'model': 'custom-model', 'choices': [{'index': 0, 'finish_reason': 'stop',
            'message': {'role': 'assistant', 'content': '{"quote":"source"}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        assert json.loads(_completion([], provider='groq', model='custom-model', http_client=transport))['quote'] == 'source'
    assert requests[0]['model'] == 'custom-model'
    assert requests[0]['response_format'] == {'type': 'json_object'}


def test_invalid_response_has_no_instructions():
    from src.generation.grounded import compose_answer
    evidence = [{'id': 'S1', 'doc_id': '1', 'order': 0, 'title': 'Filter replacement',
                 'text': 'Remove the filter.', 'manual_step_count': 1}]
    for content in ('not JSON', '[]', '{"quote":"Invented instructions", "source_id":"S1"}'):
        answer = compose_answer('Replace the filter', evidence, {}, lambda _: content)
        assert answer['evidence_summary'] == ''
        assert answer['validation_warnings']
        assert answer['repair_steps'][0]['instruction'] == 'Remove the filter.'

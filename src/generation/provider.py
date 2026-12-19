"""Common cloud LLM provider interface: Gemini primary, Groq secondary, zero OpenAI dependency."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

load_dotenv(Path(__file__).resolve().parents[2] / '.env.local', override=False)

DEFAULTS = {
    'gemini': 'gemini-3.5-flash-lite',
    'groq': 'openai/gpt-oss-20b',
    'ollama': 'qwen2.5:7b',
}
GROQ_CHAT_URL = 'https://api.groq.com/openai/v1/chat/completions'
PLACEHOLDERS = {'', 'replace_with_your_key', 'replace_with_your_gemini_key', 'replace_with_your_groq_key'}


class AnswerGenerationError(ValueError):
    """Validation or provider failure during answer generation."""


class ProviderError(AnswerGenerationError):
    """Base sanitized provider error for controlled failover and user reporting."""
    error_code = 'failed'

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class ProviderAuthError(ProviderError):
    error_code = 'authentication_failed'


class ProviderRateLimitError(ProviderError):
    error_code = 'rate_limited'


class ProviderModelError(ProviderError):
    error_code = 'model_unavailable'


class ProviderTimeoutError(ProviderError):
    error_code = 'llm_timeout'


class ProviderUnavailableError(ProviderError):
    error_code = 'llm_unavailable'


class ProviderResponseError(ProviderError):
    error_code = 'invalid_response'


def _provider_key(provider: str) -> str:
    if provider == 'gemini':
        key = (os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY') or '').strip()
    else:
        key = os.environ.get(f'{provider.upper()}_API_KEY', '').strip()
    return '' if key in PLACEHOLDERS else key


def is_provider_configured(provider: str) -> bool:
    if provider == 'ollama':
        return bool(
            os.environ.get('OLLAMA_MODEL')
            or os.environ.get('OLLAMA_HOST')
            or os.environ.get('LLM_PROVIDER', '').strip().lower() == 'ollama'
        )
    if provider in {'gemini', 'groq'}:
        return bool(_provider_key(provider))
    return False


def configured_model(provider: str) -> str | None:
    if provider not in DEFAULTS:
        return None
    val = os.environ.get(f'{provider.upper()}_MODEL', '').strip()
    return val or DEFAULTS[provider]


def llm_provider() -> str | None:
    raw = os.environ.get('LLM_PROVIDER', '').strip().lower()
    if raw in {'disabled', 'none', 'off'}:
        return 'disabled'
    if raw and raw != 'auto':
        return raw
    if is_provider_configured('gemini'):
        return 'gemini'
    if is_provider_configured('groq'):
        return 'groq'
    return 'gemini' if raw == 'auto' else None


def provider_chain(primary: str | None = None, *, allow_fallback: bool = True) -> list[str]:
    """Return ordered configured providers: Gemini primary -> Groq secondary."""
    chosen = (primary or llm_provider() or '').strip().lower()
    if chosen in {'', 'disabled', 'none', 'off'}:
        return []
    if chosen == 'auto':
        candidates = ['gemini', 'groq']
    elif chosen == 'gemini':
        fallback = os.environ.get('LLM_FALLBACK_PROVIDER', 'groq').strip().lower()
        candidates = ['gemini']
        if allow_fallback and fallback == 'groq':
            candidates.append('groq')
    elif chosen in {'groq', 'ollama'}:
        if chosen == 'ollama' and (primary == 'ollama' or os.environ.get('LLM_PROVIDER', '').strip().lower() == 'ollama'):
            return ['ollama']
        candidates = [chosen]
    else:
        return []
    return [p for p in candidates if is_provider_configured(p)]


def provider_config() -> dict[str, Any]:
    provider = llm_provider()
    chain = provider_chain(provider)
    if provider == 'disabled':
        return {
            'provider': 'disabled',
            'configured': False,
            'model': None,
            'error': 'disabled',
            'fallback_provider': None,
            'fallback_configured': False,
            'service_verified': False,
        }
    active = chain[0] if chain else provider
    valid = active in DEFAULTS
    configured = bool(chain)
    fallback = chain[1] if len(chain) > 1 else None
    return {
        'provider': active,
        'configured': configured,
        'model': configured_model(active) if valid else None,
        'error': None if configured else ('missing_api_key' if valid else ('unsupported_provider' if active else 'unconfigured')),
        'fallback_provider': fallback,
        'fallback_configured': bool(fallback and is_provider_configured(fallback)),
        'service_verified': False,
    }


def _timeout_and_retries() -> tuple[float, int]:
    try:
        timeout = float(os.environ.get('LLM_TIMEOUT_SECONDS', '30'))
        retries = int(os.environ.get('LLM_MAX_RETRIES', '0'))
        if not 1 <= timeout <= 120 or not 0 <= retries <= 2:
            raise ValueError
        return timeout, retries
    except ValueError:
        raise ProviderError('Invalid LLM timeout/retry configuration') from None


def _http_status_to_error(status: int, provider: str) -> ProviderError:
    if status == 401:
        return ProviderAuthError(f'{provider} rejected its API key.', status_code=status)
    if status == 429:
        return ProviderRateLimitError(f'{provider} rate/quota limit reached.', status_code=status)
    if status in {403, 404}:
        return ProviderModelError(f'{provider} model or access unavailable.', status_code=status)
    if status in {408, 504}:
        return ProviderTimeoutError(f'{provider} request timed out.', status_code=status)
    if status >= 500:
        return ProviderUnavailableError(f'{provider} service unavailable.', status_code=status)
    return ProviderResponseError(f'{provider} returned HTTP {status}.', status_code=status)


def _strip_additional_properties(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_additional_properties(v) for k, v in obj.items() if k != 'additionalProperties'}
    if isinstance(obj, list):
        return [_strip_additional_properties(item) for item in obj]
    return obj


def _gemini_schema(response_schema: Any) -> Any:
    if response_schema is None:
        return None
    if hasattr(response_schema, 'model_json_schema'):
        return _strip_additional_properties(response_schema.model_json_schema())
    if isinstance(response_schema, dict):
        return _strip_additional_properties(response_schema)
    return response_schema


def _call_gemini(
    messages: list[dict],
    *,
    model: str,
    timeout: float,
    response_schema: Any = None,
    gemini_client: Any = None,
) -> str:
    key = _provider_key('gemini')
    if gemini_client is None and not key:
        raise ProviderAuthError('Set GEMINI_API_KEY on the server')
    system_parts = [m['content'] for m in messages if m.get('role') == 'system' and m.get('content')]
    user_parts = [
        f"{m.get('role', 'user')}: {m.get('content', '')}" if m.get('role') != 'user' else m.get('content', '')
        for m in messages if m.get('role') != 'system'
    ]
    contents = '\n\n'.join(user_parts) or ''
    config_kwargs: dict[str, Any] = {
        'temperature': 0.0,
        'response_mime_type': 'application/json',
    }
    if system_parts:
        config_kwargs['system_instruction'] = '\n\n'.join(system_parts)
    if response_schema is not None:
        config_kwargs['response_schema'] = _gemini_schema(response_schema)
    config = genai_types.GenerateContentConfig(**config_kwargs)

    owned = gemini_client is None
    client = gemini_client or genai.Client(
        api_key=key,
        http_options=genai_types.HttpOptions(timeout=int(timeout * 1000)),
    )
    try:
        response = client.models.generate_content(model=model, contents=contents, config=config)
        try:
            text = getattr(response, 'text', None)
        except ValueError as exc:
            raise ProviderResponseError('Gemini blocked or returned unreadable text') from exc
        if not isinstance(text, str) or not text.strip():
            raise ProviderResponseError('Gemini returned no text')
        return text
    except ProviderError:
        raise
    except genai_errors.APIError as exc:
        code = getattr(exc, 'code', None) or 500
        lowered = str(exc).lower()
        if code == 400 and ('api_key_invalid' in lowered or 'api key not valid' in lowered):
            raise ProviderAuthError('Gemini rejected its API key.', status_code=400) from exc
        if code == 403 and 'quota' in lowered:
            raise ProviderRateLimitError('Gemini free-tier quota exceeded.', status_code=429) from exc
        raise _http_status_to_error(int(code), 'Gemini') from exc
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ProviderTimeoutError('Gemini request timed out.') from exc
    except (httpx.ConnectError, httpx.TransportError, OSError) as exc:
        raise ProviderUnavailableError('Gemini service is unavailable.') from exc
    finally:
        if owned and hasattr(client, 'close'):
            try:
                client.close()
            except Exception:
                pass


def _call_groq(
    messages: list[dict],
    *,
    model: str,
    timeout: float,
    http_client: httpx.Client | None = None,
) -> str:
    key = _provider_key('groq')
    if not key:
        raise ProviderAuthError('Set GROQ_API_KEY on the server')
    owned = http_client is None
    client = http_client or httpx.Client(timeout=timeout)
    try:
        response = client.post(
            GROQ_CHAT_URL,
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
            json={
                'model': model,
                'temperature': 0,
                'response_format': {'type': 'json_object'},
                'messages': messages,
            },
        )
        if response.status_code >= 400:
            raise _http_status_to_error(response.status_code, 'Groq')
        data = response.json()
        choices = data.get('choices') or []
        content = (choices[0].get('message') or {}).get('content') if choices else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderResponseError('Groq returned no text')
        return content
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderTimeoutError('Groq request timed out.') from exc
    except (httpx.ConnectError, httpx.TransportError) as exc:
        raise ProviderUnavailableError('Groq service is unavailable.') from exc
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ProviderResponseError('Groq returned malformed JSON envelope.') from exc
    finally:
        if owned:
            client.close()


def _call_ollama(
    messages: list[dict],
    *,
    model: str,
    http_client: httpx.Client | None = None,
) -> str:
    url = os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434').rstrip('/') + '/api/chat'
    owned = http_client is None
    client = http_client or httpx.Client(timeout=180)
    try:
        response = client.post(
            url,
            json={
                'model': model,
                'messages': messages,
                'stream': False,
                'format': 'json',
                'options': {'temperature': 0, 'num_predict': 512},
            },
        )
        if response.status_code >= 400:
            raise _http_status_to_error(response.status_code, 'Ollama')
        content = (response.json().get('message') or {}).get('content')
        if not isinstance(content, str) or not content.strip():
            raise ProviderResponseError('Ollama returned no text')
        return content
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise ProviderTimeoutError('Ollama request timed out.') from exc
    except (httpx.ConnectError, httpx.TransportError) as exc:
        raise ProviderUnavailableError('Ollama service is unavailable.') from exc
    finally:
        if owned:
            client.close()


def complete_json(
    messages: list[dict],
    *,
    provider: str | None = None,
    model: str | None = None,
    response_schema: Any = None,
    allow_fallback: bool = True,
    http_client: httpx.Client | None = None,
    gemini_client: Any = None,
    client: Any = None,
) -> tuple[str, dict[str, Any]]:
    """Invoke primary provider (Gemini) with single-hop failover to secondary (Groq)."""
    if client is not None:
        start = time.perf_counter()
        response = client.chat.completions.create(
            model=model or configured_model(provider or 'groq') or '',
            temperature=0,
            response_format={'type': 'json_object'},
            messages=messages,
        )
        if not response.choices or not isinstance(response.choices[0].message.content, str):
            raise ProviderResponseError('Provider returned no text')
        elapsed = round((time.perf_counter() - start) * 1000, 1)
        used = provider or 'groq'
        return response.choices[0].message.content, {
            'provider': used,
            'model': model or configured_model(used),
            'latency_ms': elapsed,
            'attempts': [{'provider': used, 'model': model or configured_model(used), 'status': 'ok', 'latency_ms': elapsed}],
        }

    timeout, _retries = _timeout_and_retries()
    if provider is not None and provider not in {'auto', 'gemini', 'groq', 'ollama'}:
        raise ProviderModelError('LLM_PROVIDER must be gemini, groq, ollama, auto, or disabled')
    chain = provider_chain(provider, allow_fallback=allow_fallback)
    if not chain:
        target = provider or llm_provider() or 'gemini'
        if target in {'gemini', 'groq'} and not is_provider_configured(target):
            env_name = 'GEMINI_API_KEY' if target == 'gemini' else 'GROQ_API_KEY'
            raise ProviderAuthError(f'Set {env_name} on the server')
        raise ProviderUnavailableError('No LLM provider is configured.')

    attempts: list[dict[str, Any]] = []
    last_exc: Exception | None = None
    for index, name in enumerate(chain):
        selected_model = (model if index == 0 and model else None) or configured_model(name) or DEFAULTS[name]
        start = time.perf_counter()
        try:
            if name == 'gemini':
                text = _call_gemini(
                    messages, model=selected_model, timeout=timeout,
                    response_schema=response_schema, gemini_client=gemini_client,
                )
            elif name == 'groq':
                text = _call_groq(messages, model=selected_model, timeout=timeout, http_client=http_client)
            else:
                text = _call_ollama(messages, model=selected_model, http_client=http_client)
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            attempts.append({'provider': name, 'model': selected_model, 'status': 'ok', 'latency_ms': elapsed})
            return text, {
                'provider': name,
                'model': selected_model,
                'latency_ms': elapsed,
                'attempts': attempts,
            }
        except (ProviderError, httpx.HTTPError) as exc:
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            code, _ = public_error(exc)
            attempts.append({'provider': name, 'model': selected_model, 'status': code, 'latency_ms': elapsed})
            last_exc = exc
            # Never loop or retry same provider repeatedly; try secondary once if available.
            continue

    assert last_exc is not None
    last_exc.attempts = attempts
    raise last_exc


def public_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, ProviderAuthError):
        return 'authentication_failed', 'The LLM provider rejected its API key. Check server configuration.'
    if isinstance(exc, ProviderRateLimitError):
        return 'rate_limited', 'The LLM rate/quota limit was reached. Retry later.'
    if isinstance(exc, ProviderModelError):
        return 'model_unavailable', 'The configured model is unavailable to this account. Check the model setting.'
    if isinstance(exc, (ProviderTimeoutError, httpx.TimeoutException, TimeoutError)):
        return 'llm_timeout', 'The LLM request timed out. Manual references remain available.'
    if isinstance(exc, (ProviderUnavailableError, httpx.ConnectError)):
        message = 'The LLM service is unavailable. Manual references remain available.'
        if llm_provider() == 'ollama':
            message += ' Start Ollama and retry.'
        return 'llm_unavailable', message
    if isinstance(exc, ProviderResponseError):
        return 'failed', 'The LLM returned an invalid response. Manual references remain available.'
    if isinstance(exc, httpx.HTTPStatusError):
        mapped = _http_status_to_error(exc.response.status_code, 'Provider')
        return public_error(mapped)
    # Support legacy mock exceptions in existing tests without importing openai.
    name = type(exc).__name__
    legacy = {
        'AuthenticationError': ('authentication_failed', 'The LLM provider rejected its API key. Check server configuration.'),
        'RateLimitError': ('rate_limited', 'The LLM rate/quota limit was reached. Retry later.'),
        'NotFoundError': ('model_unavailable', 'The configured model is unavailable to this account. Check the model setting.'),
        'PermissionDeniedError': ('model_unavailable', 'The configured model is unavailable to this account. Check the model setting.'),
        'APITimeoutError': ('llm_timeout', 'The LLM request timed out. Manual references remain available.'),
        'APIConnectionError': ('llm_unavailable', 'The LLM service is unavailable. Manual references remain available.'),
    }
    if name in legacy:
        return legacy[name]
    return 'failed', 'The LLM did not produce a validated answer. Manual references remain available.'

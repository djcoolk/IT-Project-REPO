"""Small OpenAI-compatible chatbot provider layer.

Both local runtimes (Ollama, LM Studio, llama.cpp server, ...) and cloud
providers (Groq) expose an OpenAI-compatible `/chat/completions` and `/models`
API, so a single driver handles all of them. Providers are configured in `.env`
and models are discovered dynamically from each provider's `/models` endpoint.
"""
from dataclasses import dataclass
import os

import requests
from django.core.cache import cache

DISCOVERY_CACHE_KEY = 'chatbot_models'
DISCOVERY_CACHE_SECONDS = 20
MAX_HISTORY = 10
DISCOVERY_TIMEOUT_LOCAL = 1.5
DISCOVERY_TIMEOUT_CLOUD = 5

SYSTEM_PROMPT = (
    "You are a warm, empathetic mental wellbeing support chatbot. "
    "Listen actively, acknowledge the user's feelings, and offer gentle, "
    "practical suggestions such as self-care, stress relief, and reaching out "
    "to people they trust. Do not diagnose, prescribe, or make medical claims. "
    "If the user mentions crisis, self-harm, or danger, encourage them to "
    "contact local emergency services or a crisis helpline right away."
)


class ChatbotUnavailable(Exception):
    """Raised when no configured model can produce a reply."""


class InvalidSelection(Exception):
    """Raised when the requested model is not in the discovered model list."""


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    api_key_env: str
    timeout: int
    local: bool


def _env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def get_providers():
    """Return the configured providers, local first."""
    providers = [
        Provider(
            id='local',
            label='Local',
            base_url=os.getenv(
                'CHATBOT_LOCAL_URL', 'http://127.0.0.1:11434/v1'
            ).rstrip('/'),
            api_key_env='',
            timeout=_env_int('CHATBOT_LOCAL_TIMEOUT', 120),
            local=True,
        ),
        Provider(
            id='groq',
            label='Groq',
            base_url=os.getenv(
                'CHATBOT_GROQ_URL', 'https://api.groq.com/openai/v1'
            ).rstrip('/'),
            api_key_env='GROQ_API_KEY',
            timeout=_env_int('CHATBOT_GROQ_TIMEOUT', 20),
            local=False,
        ),
    ]
    return providers


def get_provider(provider_id):
    for provider in get_providers():
        if provider.id == provider_id:
            return provider
    return None


def _api_key(provider):
    if not provider.api_key_env:
        return ''
    return os.getenv(provider.api_key_env, '').strip()


def _headers(provider):
    headers = {'Content-Type': 'application/json'}
    key = _api_key(provider)
    if key:
        headers['Authorization'] = f'Bearer {key}'
    return headers


def _is_chat_model(model_id):
    """Hide non-chat models (speech, embeddings, ...) from cloud lists."""
    lowered = model_id.lower()
    ignored = ('whisper', 'tts', 'orpheus', 'embed', 'moderation', 'guard')
    return not any(part in lowered for part in ignored)


def _discover_provider_models(provider):
    if provider.api_key_env and not _api_key(provider):
        return []

    timeout = DISCOVERY_TIMEOUT_LOCAL if provider.local else DISCOVERY_TIMEOUT_CLOUD
    try:
        response = requests.get(
            f'{provider.base_url}/models',
            headers=_headers(provider),
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        return []

    discovered = []
    for entry in payload.get('data', []) if isinstance(payload, dict) else []:
        model_id = entry.get('id') if isinstance(entry, dict) else None
        if not model_id or not _is_chat_model(model_id):
            continue
        discovered.append({
            'id': f'{provider.id}::{model_id}',
            'provider': provider.id,
            'provider_label': provider.label,
            'model': model_id,
            'local': provider.local,
        })

    discovered.sort(key=lambda item: item['model'].lower())
    return discovered


def discover_models(use_cache=True):
    """Return available models across all providers (local first)."""
    if use_cache:
        cached = cache.get(DISCOVERY_CACHE_KEY)
        if cached is not None:
            return cached

    models = []
    for provider in get_providers():
        models.extend(_discover_provider_models(provider))

    cache.set(DISCOVERY_CACHE_KEY, models, DISCOVERY_CACHE_SECONDS)
    return models


def clear_discovery_cache():
    cache.delete(DISCOVERY_CACHE_KEY)


def resolve_selection(selection):
    """Return (valid, candidates) for 'auto' or 'provider::model' selection.

    In auto mode candidates are ordered local first, then cloud.
    """
    models = discover_models()
    if not selection or selection == 'auto':
        ordered = sorted(models, key=lambda item: 0 if item['local'] else 1)
        return True, ordered

    matches = [item for item in models if item['id'] == selection]
    if not matches:
        return False, []
    return True, matches


def build_messages(history, user_input):
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]
    for entry in history[-MAX_HISTORY:]:
        messages.append({'role': 'user', 'content': entry.get('user', '')})
        messages.append({'role': 'assistant', 'content': entry.get('bot', '')})
    messages.append({'role': 'user', 'content': user_input})
    return messages


def call_model(provider, model, messages):
    response = requests.post(
        f'{provider.base_url}/chat/completions',
        headers=_headers(provider),
        json={'model': model, 'messages': messages},
        timeout=provider.timeout,
    )
    response.raise_for_status()
    payload = response.json()
    reply = payload['choices'][0]['message']['content']
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError('Empty reply from model.')
    return reply.strip()


def generate_reply(selection, history, user_input):
    """Get a reply, trying candidates in order (auto falls back local -> cloud).

    Returns (reply, selected_model_id). Raises InvalidSelection for unknown
    model ids and ChatbotUnavailable when no provider replies.
    """
    valid, candidates = resolve_selection(selection)
    if not valid:
        raise InvalidSelection(selection)
    if not candidates:
        raise ChatbotUnavailable()

    messages = build_messages(history, user_input)
    for candidate in candidates:
        provider = get_provider(candidate['provider'])
        if provider is None:
            continue
        try:
            reply = call_model(provider, candidate['model'], messages)
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            continue
        return reply, candidate['id']

    raise ChatbotUnavailable()

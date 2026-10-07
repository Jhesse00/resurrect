import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from controller.agents.diagnostic import DiagnosticAgent
from shared.contracts import Scan


@pytest.mark.parametrize('response_format', ['json_schema', 'json_object'])
def test_provider_format_keeps_strict_diagnosis_validation(settings, profile, monkeypatch, response_format):
    settings.model_base_url = 'https://provider'
    settings.model_name = 'qualified-model'
    settings.model_response_format = response_format
    monkeypatch.setenv(settings.model_key_env, 'test-credential')
    payloads = []
    answer = {
        'diagnosis': 'unknown', 'confidence': 0.0,
        'evidence_ids': [str(profile.device_id)], 'playbook': 'repair_bcd',
        'explanation': 'Insufficient evidence; execution must be denied by policy.',
    }

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(answer)}}]})

    client_type = httpx.AsyncClient
    monkeypatch.setattr(
        'controller.agents.diagnostic.httpx.AsyncClient',
        lambda **kwargs: client_type(transport=httpx.MockTransport(handler), **kwargs),
    )
    scan = Scan(device_id=profile.device_id, session_id=profile.device_id, findings=[], compatible=True)
    result = asyncio.run(DiagnosticAgent(settings).diagnose(scan, profile, []))
    assert result.diagnosis == 'unknown'
    assert payloads[0]['response_format']['type'] == response_format
    if response_format == 'json_object':
        assert 'JSON object matching this schema' in payloads[0]['messages'][0]['content']

    answer['shell_command'] = 'untrusted'
    with pytest.raises(ValueError, match='Structured diagnosis failed'):
        asyncio.run(DiagnosticAgent(settings).diagnose(scan, profile, []))


def test_unknown_provider_format_is_rejected(settings):
    with pytest.raises(ValidationError):
        type(settings).model_validate({**settings.model_dump(), 'model_response_format': 'text'})

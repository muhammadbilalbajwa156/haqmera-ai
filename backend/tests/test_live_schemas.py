"""Every structured-output schema the backend sends to Gemini must be accepted by Vertex.

Regression for 2026-12-01: mock tests passed while Vertex rejected the router schema (38 optional slots, then a
38-value nested enum) and the document-extraction schema (maxItems 40) with 400 INVALID_ARGUMENT. Only a live call
detects this, so this test sends each provider-facing schema once.
"""

import os

import pytest
from google import genai
from google.genai import types

from haqmera.agents.wage import WageSlots
from haqmera.assistant.onboarding import OnboardingExtraction
from haqmera.automation.evidence_ai import DocumentCandidate
from haqmera.core.routing import RouterOutput
from haqmera.legal.answer import CandidateAnswer
from haqmera.models.diagnostics import DiagnosticResponse
from haqmera.models.genai_client import _PROVIDER_SCHEMAS
from haqmera.schemas.diary import ExtractedPayment

GEMINI_SCHEMAS = [
    RouterOutput,
    WageSlots,
    ExtractedPayment,
    DocumentCandidate,
    CandidateAnswer,
    DiagnosticResponse,
    OnboardingExtraction,
]


@pytest.mark.live
@pytest.mark.parametrize("model", GEMINI_SCHEMAS, ids=lambda m: m.__name__)
def test_vertex_accepts_provider_schema(model) -> None:
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        pytest.skip("GOOGLE_CLOUD_PROJECT is required for live schema checks")
    wire = _PROVIDER_SCHEMAS.get(model, (model, None))[0]
    client = genai.Client(
        vertexai=True,
        project=project,
        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
        http_options=types.HttpOptions(api_version="v1"),
    )
    client.models.generate_content(
        model=os.environ.get("LIGHTWEIGHT_MODEL", "gemini-3.5-flash-lite"),
        contents="Synthetic schema check: amount 800 on 2026-11-30.",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=wire.model_json_schema(),
            max_output_tokens=256,
        ),
    )

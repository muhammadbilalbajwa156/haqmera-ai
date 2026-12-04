"""Explicit provider selection. Vertex uses Application Default Credentials."""

from google import genai
from google.genai import types

from haqmera.config import AIProvider, Settings
from haqmera.core.interfaces import CostEstimator, LLMClient
from haqmera.models.errors import ModelAuthError
from haqmera.models.genai_client import GenAIClient


def build_llm_client(settings: Settings, cost_estimator: CostEstimator) -> LLMClient | None:
    if settings.ai_provider == AIProvider.DISABLED:
        return None
    return GenAIClient(settings, cost_estimator)


def build_sdk_client(settings: Settings) -> genai.Client:
    options = types.HttpOptions(
        api_version="v1" if settings.ai_provider == AIProvider.VERTEX else "v1beta",
        timeout=max(1, int(settings.model_timeout_seconds * 1000)),
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    if settings.ai_provider == AIProvider.VERTEX:
        # Explicit project and location cause this SDK to select ADC over ambient API keys.
        return genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
            http_options=options,
        )
    key = settings.gemini_api_key.get_secret_value().strip() if settings.gemini_api_key is not None else ""
    if not key:
        raise ModelAuthError()
    return genai.Client(vertexai=False, api_key=key, http_options=options)

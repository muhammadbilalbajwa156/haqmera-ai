"""App-local OpenTelemetry configuration. Trace spans carry only explicit safe attributes."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from opentelemetry import trace
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from haqmera.config import Settings

SAFE_AGENT_NAMES = frozenset({"HaqMeraCore", "PersonalAssistantAgent", "RightsResolutionAgent"})
SAFE_TOOLS = frozenset(
    {
        "create_wage_entry",
        "patch_profile",
        "set_language",
        "get_profile",
        "list_wage_entries",
        "summarize",
        "wage_calculator",
        "get_wages",
        "wage_summary",
        "save_confirmation",
        "calculate_wages",
        "compare_wage",
        "get_session",
        "get_confirmation",
        "resolve_confirmation",
        "search_legal_library",
        "voice_synthesize",
    }
)
SAFE_MODELS = frozenset({"gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro-preview"})
tracer_context: ContextVar[trace.Tracer | None] = ContextVar("haqmera_tracer", default=None)


def get_tracer() -> trace.Tracer:
    return tracer_context.get() or trace.NoOpTracer()


def make_tracing(settings: Settings) -> TracerProvider:
    provider = TracerProvider(resource=Resource({"service.name": "haqmera-api"}), shutdown_on_exit=False)
    if settings.otel_exporter == "console":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    elif settings.otel_exporter == "gcp":
        exporter = CloudTraceSpanExporter(project_id=settings.google_cloud_project)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


@contextmanager
def activity_span(name: str, **attributes: str | int | float) -> Iterator[trace.Span]:
    with get_tracer().start_as_current_span(name, record_exception=False, set_status_on_exception=False) as span:
        for key, value in attributes.items():
            span.set_attribute(key, value)
        yield span

"""Opt-in smoke test. Synthesizes a short fixture locally and sends one paid Vertex turn."""

import asyncio
import os
import shutil
import subprocess
from time import perf_counter

import pytest
from google.genai import types

from haqmera.schemas.common import Language
from haqmera.voice_live.config import INPUT_RATE, LOCATION, MODEL, OUTPUT_RATE
from haqmera.voice_live.provider import connect_vertex
from haqmera.voice_live.usage import Usage


@pytest.mark.live
async def test_vertex_adc_pcm_transcription_and_tool() -> None:
    project = os.getenv("VOICE_LIVE_TEST_PROJECT")
    flite = shutil.which("ffmpeg")
    if not project or not flite:
        pytest.skip("set VOICE_LIVE_TEST_PROJECT and install ffmpeg with the flite filter")
    fixture = await asyncio.to_thread(
        subprocess.run,
        [
            flite,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "flite=text=Please read my briefing",
            "-ac",
            "1",
            "-ar",
            str(INPUT_RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        check=True,
        capture_output=True,
        timeout=10,
    )
    audio = fixture.stdout
    usage = Usage()
    input_parts: list[str] = []
    output_parts: list[str] = []
    tools: list[str] = []
    activities: set[str] = set()
    setup = perf_counter()
    handle = None
    async with asyncio.timeout(25), connect_vertex(project, Language.ENGLISH, resumable=True, handle=None) as session:
        usage.setup_ms = round((perf_counter() - setup) * 1000, 1)

        async def send() -> None:
            chunk_size = INPUT_RATE * 2 // 25
            for offset in range(0, len(audio), chunk_size):
                chunk = audio[offset : offset + chunk_size]
                await session.send_realtime_input(
                    audio=types.Blob(data=chunk, mime_type=f"audio/pcm;rate={INPUT_RATE}")
                )
                usage.input_bytes += len(chunk)
                await asyncio.sleep(0.04)
            await session.send_realtime_input(audio_stream_end=True)

        start = perf_counter()
        sender = asyncio.create_task(send())
        try:
            while not (usage.output_bytes and output_parts):
                async for message in session.receive():
                    if message.usage_metadata:
                        usage.record(message.usage_metadata)
                        print("Vertex metadata", message.usage_metadata.model_dump(mode="json", exclude_none=True))
                    if message.session_resumption_update and message.session_resumption_update.resumable:
                        handle = message.session_resumption_update.new_handle
                    if activity := message.voice_activity:
                        activities.add(activity.voice_activity_type)
                    if message.tool_call:
                        for call in message.tool_call.function_calls or []:
                            assert call.id and call.name == "get_briefing" and not call.args
                            tools.append(call.name)
                            usage.tool_calls += 1
                            await session.send_tool_response(
                                function_responses=types.FunctionResponse(
                                    name=call.name,
                                    id=call.id,
                                    response={
                                        "status": "success",
                                        "facts": {"scope": "primary_job", "today_total_pkr": "800"},
                                    },
                                )
                            )
                    if content := message.server_content:
                        if content.turn_complete:
                            usage.turns += 1
                            print("Vertex turn boundary", content.interaction_status, content.turn_complete_reason)
                        if content.input_transcription and content.input_transcription.text:
                            input_parts.append(content.input_transcription.text)
                        if content.output_transcription and content.output_transcription.text:
                            output_parts.append(content.output_transcription.text)
                        for part in content.model_turn.parts or [] if content.model_turn else []:
                            if part.inline_data and part.inline_data.data and not part.thought:
                                assert part.inline_data.mime_type == f"audio/pcm;rate={OUTPUT_RATE}"
                                usage.output_bytes += len(part.inline_data.data)
                                if usage.first_audio_ms is None:
                                    usage.first_audio_ms = round((perf_counter() - start) * 1000, 1)
            await sender
        finally:
            if not sender.done():
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
    assert handle
    async with asyncio.timeout(8), connect_vertex(project, Language.ENGLISH, resumable=True, handle=handle):
        usage.reconnects += 1
        print("Vertex accepted the checkpoint on a second connection")
    print("Vertex Live", MODEL, LOCATION, usage.snapshot(), "activity", sorted(activities))
    print("Synthetic-only transcripts", repr("".join(input_parts)), repr("".join(output_parts)), "tools", tools)
    assert usage.output_bytes > 0 and usage.metadata_events
    assert "brief" in "".join(input_parts).lower()
    english_reply = "".join(output_parts).lower()
    assert "800" in english_reply or "eight hundred" in english_reply
    assert "rupee" in english_reply or "pkr" in english_reply
    assert tools == ["get_briefing"]
    assert {"ACTIVITY_START", "ACTIVITY_END"} <= activities

"""Audit (aud-sec): a second worker cannot drive another worker's turn-based voice session or employment rows."""

import pytest

from evaluations.phase6.mock import PREFIX, build_app, new_session, response_data, seed_worker, send_message, wav

VOICE = PREFIX + "/voice"
INTRUDER = "different-worker"
JOB = {
    "province": "punjab",
    "occupation": "workshop helper",
    "employment_type": "daily_wage",
    "start_date": "2026-11-01",
    "wage_amount_pkr": "1200",
    "wage_period": "daily",
    "payment_schedule": "daily",
}


@pytest.fixture
async def app():
    state = build_app()
    await seed_worker(state.repo)
    await seed_worker(state.repo, INTRUDER)
    return state


async def test_foreign_voice_session_id_is_not_found_on_every_turn_route(app):
    async with app.client() as owner, app.client(INTRUDER) as intruder:
        sid = await new_session(owner)
        reply = await send_message(owner, sid, action="GENERAL_HELP")
        attempts = (
            ("json", "session", {"session_id": sid}),
            ("json", "session", {"session_id": sid, "language": "pa"}),
            ("json", "message", {"session_id": sid, "utterance_id": "x-1", "action": "GENERAL_HELP"}),
            ("json", "synthesize", {"session_id": sid, "response_id": reply["response_id"]}),
            ("json", "synthesize", {"session_id": sid, "text": "hello"}),
            ("json", "interrupt", {"session_id": sid}),
            ("json", "end", {"session_id": sid}),
            ("form", "transcribe", {"session_id": sid}),
        )
        for kind, route, body in attempts:
            if kind == "form":
                result = await intruder.post(
                    f"{VOICE}/{route}", data=body, files={"audio": ("v.wav", wav(), "audio/wav")}
                )
            else:
                result = await intruder.post(f"{VOICE}/{route}", json=body)
            assert result.status_code in (403, 404), (route, result.status_code, result.text)
        # The owner's session was neither ended nor interrupted by the attempts.
        state = response_data(await owner.post(f"{VOICE}/session", json={"session_id": sid}))
        assert state["session_id"] == sid and not state["ended"] and not state["interrupted"]
        assert state["language"] == "en"


async def test_foreign_employment_cannot_be_read_patched_or_deleted(app):
    async with app.client() as owner, app.client(INTRUDER) as intruder:
        for client in (owner, intruder):
            consents = {"store_employment_details": True, "store_profile_details": True}
            response_data(await client.patch(f"{PREFIX}/profile/consents", json={"consents": consents}))
        job = response_data(await owner.post(f"{PREFIX}/employment", json=JOB), 201)
        path = f"{PREFIX}/employment/{job['employment_id']}"
        assert response_data(await intruder.get(f"{PREFIX}/employment")) == []
        patched = await intruder.patch(path, json={"occupation": "changed"}, headers={"If-Match": '"1"'})
        assert patched.status_code in (403, 404), patched.text
        assert (await intruder.delete(path)).status_code in (403, 404)
        assert (await intruder.patch(path, json={"occupation": "changed"})).status_code in (403, 404)
        assert (await intruder.get(f"{path}/terms")).status_code in (403, 404)
        rows = response_data(await owner.get(f"{PREFIX}/employment"))
        assert [row["employment_id"] for row in rows] == [job["employment_id"]]
        assert rows[0]["occupation"] == "workshop helper"

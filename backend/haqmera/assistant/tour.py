"""Spoken app tour from reusable templates (zero model calls), with pause / replay / skip / continue state."""

from __future__ import annotations

from haqmera.assistant import copy, store
from haqmera.assistant.localisation import localisation
from haqmera.assistant.preferences import get_preferences
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import LOCALE_KEYS, Locale
from haqmera.runtime.errors import InvalidRequest
from haqmera.schemas.assistant import (
    AssistantAction,
    TourProgress,
    TourProgressRequest,
    TourState,
    TourStep,
    TourView,
)
from haqmera.schemas.common import utcnow

DOC = "current"


def tour_steps(locale: Locale, voice) -> list[TourStep]:  # type: ignore[no-untyped-def]
    i = LOCALE_KEYS.index(locale.key)
    steps = []
    for index, (key, action, title, text) in enumerate(copy.TOUR):
        body = copy.persona(text[i], voice)
        steps.append(
            TourStep(
                index=index,
                key=key,
                title=title[i],
                text=body,
                speak_text=body,
                action=AssistantAction(action=action, label=copy.pick(copy.ACTION_LABELS, action, locale))
                if action
                else None,
            )
        )
    return steps


class TourService:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    async def view(self, principal: Principal) -> TourView:
        prefs = await get_preferences(self.repo, principal.user_id)
        locale = Locale(prefs.language, prefs.script)
        progress = await store.load(self.repo, principal.user_id, "tour", DOC, TourProgress) or TourProgress(
            user_id=principal.user_id
        )
        return TourView(
            version=copy.TOUR_VERSION,
            steps=tour_steps(locale, prefs.assistant_voice),
            state=progress.state,
            current_index=progress.current_index,
            localisation=localisation(locale.language, locale.script),
        )

    async def progress(self, principal: Principal, req: TourProgressRequest) -> TourView:
        last = len(copy.TOUR) - 1
        p = await store.load(self.repo, principal.user_id, "tour", DOC, TourProgress) or TourProgress(
            user_id=principal.user_id
        )
        if req.index is not None and req.index > last:
            raise InvalidRequest()
        match req.action:
            case "play":
                p.state, p.current_index = TourState.PLAYING, req.index if req.index is not None else p.current_index
            case "pause":
                p.state = TourState.PAUSED
            case "replay":
                p.state, p.current_index = TourState.PLAYING, req.index if req.index is not None else p.current_index
            case "next":
                if p.current_index >= last:
                    p.state = TourState.COMPLETED
                else:
                    p.state, p.current_index = TourState.PLAYING, p.current_index + 1
            case "previous":
                p.state, p.current_index = TourState.PLAYING, max(0, p.current_index - 1)
            case "skip":
                p.state = TourState.SKIPPED
            case "complete":
                p.state, p.current_index = TourState.COMPLETED, last
        p.updated_at = utcnow()
        await store.save(self.repo, principal.user_id, "tour", DOC, p)
        if p.state == TourState.COMPLETED:
            await store.record_activity(self.repo, principal.user_id, "tour_completed")
        return await self.view(principal)

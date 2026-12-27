"""Translate Codex, Claude Code and explicit CLI events to the same work cycle."""
import hashlib
import os
import uuid
import updates

from core import state
from core.commit import COMMIT, CONFIG, policy
from core.git import ROOT, changes

REMINDER = "이번 작업에서 새로 생긴 미커밋 변경을 한 번 확인하세요. 누락된 커밋만 처리하세요.\n"


def session_id():
    return os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID")


def handle(event, agent="codex"):
    name = event["hook_event_name"]
    if name not in ("UserPromptSubmit", "Stop"):
        return {}
    session = event["session_id"]
    if agent == "hook":
        session = "hook-" + hashlib.sha256(session.encode()).hexdigest()[:24]
    notice = updates.automatic(ROOT) if name == "UserPromptSubmit" else ""
    context = policy(None if agent == "codex" else session)
    active = COMMIT["enabled"] and COMMIT["auto_commit"]
    result = {}
    if name == "UserPromptSubmit":
        if active:
            turn = event.get("turn_id") or uuid.uuid4().hex
            state.begin(session, turn, event.get("prompt") == REMINDER + context)
        if notice:
            context += f"\n{notice}"
            if agent != "cli":
                context += "\n사용자에게 안내만 하고 요청 없이 업데이트를 실행하지 않는다."
        result = {"hookSpecificOutput": {"hookEventName": name, "additionalContext": context}}
    else:
        snapshot = state.read(session)
        if snapshot and event.get("turn_id", snapshot["turn"]) == snapshot["turn"]:
            if active and not event.get("stop_hook_active") and changes().keys() - set(snapshot["exclude"]):
                result = {"decision": "block", "reason": REMINDER + context}
            else:
                state.path(session).unlink(missing_ok=True)
    if CONFIG["diagnostics"]["enabled"]:
        state.record(name)
    return result

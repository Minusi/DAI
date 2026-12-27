import os

from core import state
from core.commit import COMMIT, CONFIG, policy
from core.git import changes

REMINDER = "이번 작업에서 새로 생긴 미커밋 변경을 한 번 확인하세요. 누락된 커밋만 처리하세요.\n"


def session_id():
    return os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID")


def handle(event):
    name = event["hook_event_name"]
    if name not in ("UserPromptSubmit", "Stop"):
        return {}
    session, turn = event["session_id"], event["turn_id"]
    active = COMMIT["enabled"] and COMMIT["auto_commit"]
    result = {}
    if name == "UserPromptSubmit":
        context = policy()
        if active:
            state.begin(session, turn, event.get("prompt") == REMINDER + context)
        result = {"hookSpecificOutput": {"hookEventName": name, "additionalContext": context}}
    else:
        snapshot = state.read(session)
        if snapshot.get("turn") == turn:
            if active and not event.get("stop_hook_active") and changes().keys() - set(snapshot["exclude"]):
                result = {"decision": "block", "reason": REMINDER + policy()}
            else:
                state.path(session).unlink(missing_ok=True)
    if CONFIG["diagnostics"]["enabled"]:
        state.record(name)
    return result

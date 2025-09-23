"""
Simple in-memory session store for dev usage.
Stores ephemeral tokens and user context keyed by a session id cookie.
"""

from typing import Dict, Any

_SESSIONS: Dict[str, Dict[str, Any]] = {}


def get_session(session_id: str) -> Dict[str, Any]:
    return _SESSIONS.get(session_id, {})


def set_session_token(session_id: str, provider: str, token_data: Dict[str, Any]) -> None:
    session = _SESSIONS.setdefault(session_id, {})
    session[provider] = token_data


def set_session_context(session_id: str, context: str) -> None:
    session = _SESSIONS.setdefault(session_id, {})
    session["context"] = context


def get_session_context(session_id: str) -> str:
    session = _SESSIONS.get(session_id, {})
    return str(session.get("context", ""))



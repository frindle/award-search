"""Wires the shared escalation reporter into award-search. src/escalate.py is a byte-identical copy of
escalation-sdk/escalate.py v1 (the owner's ~/bin/escalation-sdk); do not edit it here.

Off unless ESCALATION_QUEUE_URL, ESCALATION_QUEUE_TOKEN and ESCALATION_REPO are all set. Sends the shape of a failure
only (JSON keys and value types, digits as 0), never a value. Never raises."""
from . import escalate

_reporters: dict = {}


def report(component: str, error_class: str, signal: str, data, fields: dict | None = None) -> None:
    """Count one code-shaped failure for `component`; `data` is the parsed JSON that did not fit (its shape is sent)."""
    try:
        if component not in _reporters:
            _reporters[component] = escalate.from_env(component)
        rep = _reporters[component]
        if rep:
            rep.note(error_class, signal, escalate.shape_json(data), fields=fields)
    except Exception:
        pass


def reset() -> None:
    """For tests: forget cached reporters so a changed environment is read again."""
    _reporters.clear()

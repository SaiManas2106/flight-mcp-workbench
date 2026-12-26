"""Only fixed synthetic traveler profiles and bounded fault parameters reach the simulator."""
import hashlib
import json
import re
from pathlib import Path

DEFAULT = Path(__file__).with_name("suite.json")
FAULTS = ("clean", "lost_reply", "false_failure", "lost_request", "reject")
LIMIT = 10
MAX_CASES = 32


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def read_json(path, limit=4_000_000):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Repeated JSON key")
        return obj

    def reject(_):
        raise ValueError("Non-finite number")

    with Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("File exceeds size limit")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Expected strict UTF-8 JSON with unique keys") from exc


def identifier(value, field="name"):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}", value):
        raise ValueError(f"{field} must be a short synthetic label (letters, digits, dot, dash, underscore)")
    return value


def validate(suite):
    if (type(suite) is not dict or set(suite) != {"version", "cases"}
            or type(suite["version"]) is not int or suite["version"] != 1):
        raise ValueError("Expected a version 1 suite with a cases array")
    cases = suite["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError(f"Choose between 1 and {MAX_CASES} cases")
    seen = set()
    for i, item in enumerate(cases, 1):
        if type(item) is not dict or set(item) != {"id", "template", "fault", "outage"}:
            raise ValueError(f"Case {i} requires exactly id, template, fault and outage")
        name = identifier(item["id"], "Case id")
        if name in seen:
            raise ValueError("Case ids must be unique")
        seen.add(name)
        if item["template"] not in tuple("ABCDEFGH") or item["fault"] not in FAULTS:
            raise ValueError(f"Case {i} has an unknown template or fault")
        outage = item["outage"]
        if type(outage) is not int or not 0 <= outage <= LIMIT:
            raise ValueError(f"Case {i} outage must be an integer from 0 to {LIMIT}")
        if outage and item["fault"] in ("clean", "reject"):
            raise ValueError("An outage requires a lost request, lost reply or false failure")
    return suite


def load_suite(path=None):
    return validate(read_json(DEFAULT if path is None else path, limit=32_768))

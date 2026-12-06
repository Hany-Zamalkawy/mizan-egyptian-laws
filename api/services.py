"""Pure service helpers for legal temporal status and textual comparisons."""
from difflib import SequenceMatcher
from datetime import date


def temporal_status(version: dict, as_of: date) -> str:
    if not version.get("is_verified"):
        return "unverified"
    start, end = version.get("effective_from"), version.get("effective_to")
    if start is None:
        return "unknown"
    if start > as_of:
        return "not_yet_effective"
    if end is not None and end < as_of:
        return "expired"
    return "effective"


def compare_text(old_text: str, new_text: str) -> list[dict]:
    """Return a readable line diff; never describe it as legal effect analysis."""
    old_lines, new_lines = old_text.splitlines(), new_text.splitlines()
    out = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(a=old_lines, b=new_lines).get_opcodes():
        if tag == "equal":
            continue
        if tag in ("delete", "replace"):
            out.extend({"change": "removed", "text": line} for line in old_lines[i1:i2])
        if tag in ("insert", "replace"):
            out.extend({"change": "added", "text": line} for line in new_lines[j1:j2])
    return out

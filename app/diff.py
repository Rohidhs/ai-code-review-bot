"""Parse GitHub unified-diff patches so we know which new-file lines can take an inline comment."""
import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class ParsedPatch:
    added: dict = field(default_factory=dict)     # new-file line number -> text
    context: dict = field(default_factory=dict)   # unchanged lines shown in the diff
    annotated: str = ""                            # diff with line numbers, for the LLM

    @property
    def commentable(self) -> set:
        return set(self.added) | set(self.context)


def parse_patch(patch: str) -> ParsedPatch:
    parsed = ParsedPatch()
    out = []
    new = None
    for raw in (patch or "").splitlines():
        m = HUNK.match(raw)
        if m:
            new = int(m.group(1))
            out.append(raw)
            continue
        if new is None or raw.startswith("\\"):   # "\ No newline at end of file"
            continue
        if raw.startswith("+"):
            parsed.added[new] = raw[1:]
            out.append(f"{new:>5} + {raw[1:]}")
            new += 1
        elif raw.startswith("-"):
            out.append(f"      - {raw[1:]}")
        else:
            text = raw[1:] if raw.startswith(" ") else raw
            parsed.context[new] = text
            out.append(f"{new:>5}   {text}")
            new += 1
    parsed.annotated = "\n".join(out)
    return parsed


def nearest_line(valid: set, line: int, max_distance: int = 2):
    """Snap a slightly-off line number to the closest commentable line, or None."""
    if not valid:
        return None
    best = min(valid, key=lambda v: abs(v - line))
    return best if abs(best - line) <= max_distance else None

"""Pure SubRip (SRT) import/export helpers."""
from __future__ import annotations

def _seconds_to_srt(value: float) -> str:
    millis = max(0, int(round(float(value) * 1000)))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def _srt_to_seconds(value: str) -> float:
    raw = value.strip().replace(".", ",")
    parts = raw.split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid subtitle time: {value}")
    seconds_part, millis_part = parts[2].split(",", 1)
    return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(seconds_part) + int(millis_part[:3].ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[dict]:
    import re
    blocks = re.split(r"\r?\n\s*\r?\n", str(text).strip())
    result = []
    for block in blocks:
        lines = [line.rstrip("\r") for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if timing_index < 0:
            continue
        left, right = [part.strip().split()[0] for part in lines[timing_index].split("-->", 1)]
        start = _srt_to_seconds(left)
        end = _srt_to_seconds(right)
        body = "\n".join(lines[timing_index + 1:]).strip()
        if body and end > start:
            result.append({"start": start, "end": end, "text": body})
    return result


def serialize_srt(segments: list[dict]) -> str:
    lines = []
    valid = []
    for item in segments:
        try:
            start = max(0.0, float(item.get("start", 0.0)))
            end = float(item.get("end", 0.0))
            text = str(item.get("text", "")).strip()
        except (TypeError, ValueError):
            continue
        if text and end > start:
            valid.append((start, end, text))
    for index, (start, end, text) in enumerate(sorted(valid), 1):
        lines.extend((str(index), f"{_seconds_to_srt(start)} --> {_seconds_to_srt(end)}", text, ""))
    return "\n".join(lines).rstrip() + ("\n" if lines else "")


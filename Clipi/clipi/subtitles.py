"""ASS subtitle and animated text overlay generation for local FFmpeg exports."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any


def _ass_time(seconds: float) -> str:
    value = max(0.0, float(seconds))
    centiseconds = int(round(value * 100))
    whole, cs = divmod(centiseconds, 100)
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", r"\N")


def _play_resolution(aspect_ratio: str, resolution: str) -> tuple[int, int]:
    base = 1080 if str(resolution).lower().startswith("1080") else 720
    dimensions = {
        "9:16": (base, round(base * 16 / 9)),
        "16:9": (round(base * 16 / 9), base),
        "1:1": (base, base),
        "4:5": (round(base * 4 / 5), base),
    }
    return dimensions.get(str(aspect_ratio), dimensions["9:16"])


def _hex_to_ass(value: str) -> str:
    raw = str(value or "#FFFFFF").strip().lstrip("#")
    if len(raw) != 6 or any(char not in "0123456789abcdefABCDEF" for char in raw):
        raw = "FFFFFF"
    red, green, blue = raw[0:2], raw[2:4], raw[4:6]
    return f"&H00{blue.upper()}{green.upper()}{red.upper()}"


def _overlay_override(item: dict[str, Any], width: int, height: int, font_size: int) -> str:
    style = str(item.get("style", "Clean Subtitle"))
    style_map = {
        "Clean Subtitle": {"font": "Arial", "size": font_size, "highlight": "#FFB52E", "outline": "#101018", "border": 3, "bold": 1, "italic": 0},
        "Bold Pop": {"font": "Arial Black", "size": int(font_size * 1.12), "highlight": "#FFB52E", "outline": "#0B0B12", "border": 5, "bold": 1, "italic": 0},
        "Neon": {"font": "Arial Black", "size": int(font_size * 1.15), "highlight": "#C040FF", "outline": "#C040FF", "border": 6, "bold": 1, "italic": 0},
        "Minimal": {"font": "Segoe UI", "size": int(font_size * 0.92), "highlight": "#FFFFFF", "outline": "#000000", "border": 1, "bold": 0, "italic": 0},
        "Title": {"font": "Arial Black", "size": int(font_size * 1.35), "highlight": "#FFB52E", "outline": "#0B0B12", "border": 5, "bold": 1, "italic": 0},
        "Karaoke": {"font": "Arial Black", "size": int(font_size * 1.08), "highlight": "#FFD42A", "outline": "#08080D", "border": 4, "bold": 1, "italic": 0},
        "Deep Diver": {"font": "Georgia", "size": int(font_size * 0.94), "highlight": "#FFFFFF", "outline": "#17131F", "border": 1, "bold": 0, "italic": 1},
        "Beastly": {"font": "Impact", "size": int(font_size * 1.18), "highlight": "#FF493F", "outline": "#050505", "border": 6, "bold": 1, "italic": 0},
        "Pod P": {"font": "Arial", "size": int(font_size * 1.02), "highlight": "#F39AD9", "outline": "#17101B", "border": 3, "bold": 1, "italic": 0},
        "Purple Pop": {"font": "Arial Black", "size": int(font_size * 1.08), "highlight": "#B78BFF", "outline": "#10091C", "border": 4, "bold": 1, "italic": 0},
        "Mint Impact": {"font": "Arial Black", "size": int(font_size * 1.08), "highlight": "#35D7B0", "outline": "#061510", "border": 4, "bold": 1, "italic": 0},
        "Neon Glow": {"font": "Arial Black", "size": int(font_size * 1.08), "highlight": "#65F5FF", "outline": "#00BFD4", "border": 5, "bold": 1, "italic": 0},
        "Clean Minimal": {"font": "Segoe UI", "size": int(font_size * 0.98), "highlight": "#FFFFFF", "outline": "#101018", "border": 2, "bold": 0, "italic": 0},
    }
    preset = style_map.get(style, style_map["Clean Subtitle"])
    size = max(18, min(180, int(item.get("font_size", preset["size"]))))
    primary = _hex_to_ass(str(item.get("color", "#FFFFFF")))
    secondary = _hex_to_ass(str(preset["highlight"]))
    outline = _hex_to_ass(str(preset["outline"]))
    font_name = str(item.get("font", preset["font"])).replace(",", "")[:40] or preset["font"]
    position = str(item.get("position", "Bottom"))
    y = {"Top": int(height * 0.16), "Center": int(height * 0.50), "Bottom": int(height * 0.84)}.get(position, int(height * 0.84))
    alignment = {"Top": 8, "Center": 5, "Bottom": 2}.get(position, 2)
    x = width // 2
    italic = int(preset["italic"])
    bold = int(preset["bold"])
    base = (
        f"\\an{alignment}\\pos({x},{y})\\fn{font_name}\\fs{size}"
        f"\\b{bold}\\i{italic}\\c{primary}\\2c{secondary}"
        f"\\3c{outline}\\bord{preset['border']}\\shad2"
    )
    animation = str(item.get("animation", "Fade In"))
    effect = str(item.get("animation_effect") or {
        "Fade In": "fade_in", "Zoom In": "zoom_in", "Pop In": "pop_in",
        "Bounce In": "bounce_in", "Slide Up": "slide_up", "Slide Down": "slide_down",
        "Fade Out": "fade_out", "Zoom Out": "zoom_out", "Neon Pulse": "neon_pulse",
        "Float": "float", "Shake": "shake", "Typewriter": "typewriter",
    }.get(animation, "fade_in")).lower()
    duration_ms = max(100, min(3000, int(item.get("animation_duration_ms", 450))))
    try:
        intensity = max(0.2, min(1.5, float(item.get("animation_intensity", 1.0))))
    except (TypeError, ValueError):
        intensity = 1.0
    half_ms = max(80, duration_ms // 2)
    zoom_start = max(25, int(100 - 42 * intensity))
    slide_distance = int(height * 0.07 * intensity)
    bounce_peak = int(100 + 18 * intensity)
    pulse_blur = 0.8 + 1.4 * intensity
    shake_distance = int(10 * intensity)
    float_distance = int(18 * intensity)
    if effect == "fade_in":
        base += f"\\fad({int(duration_ms * intensity)},140)"
    elif effect in ("zoom_in", "pop_in"):
        base += f"\\fscx{zoom_start}\\fscy{zoom_start}\\t(0,{duration_ms},\\fscx100\\fscy100)\\fad(80,120)"
    elif effect == "bounce_in":
        base += f"\\fscx{zoom_start}\\fscy{zoom_start}\\t(0,{half_ms},\\fscx{bounce_peak}\\fscy{bounce_peak})\\t({half_ms},{duration_ms},\\fscx100\\fscy100)\\fad(70,120)"
    elif effect == "slide_up":
        base = base.replace(f"\\pos({x},{y})", f"\\move({x},{y + slide_distance},{x},{y},0,{duration_ms})") + r"\fad(80,120)"
    elif effect == "slide_down":
        base = base.replace(f"\\pos({x},{y})", f"\\move({x},{y},{x},{y + slide_distance},0,{duration_ms})") + r"\fad(80,160)"
    elif effect == "fade_out":
        base += f"\\fad(80,{int(duration_ms * intensity)})"
    elif effect == "zoom_out":
        base += f"\\fscx100\\fscy100\\t(0,{duration_ms},\\fscx{zoom_start}\\fscy{zoom_start})\\fad(80,420)"
    elif effect == "neon_pulse":
        base += f"\\blur0.8\\t(0,{half_ms},\\blur{pulse_blur:.2f})\\t({half_ms},{duration_ms},\\blur0.8)\\fad(100,100)"
    elif effect == "float":
        base = base.replace(f"\\pos({x},{y})", f"\\move({x},{y-float_distance},{x},{y+float_distance},0,{duration_ms})") + r"\fad(180,180)"
    elif effect == "shake":
        base = base.replace(f"\\pos({x},{y})", f"\\move({x-shake_distance},{y},{x+shake_distance},{y},0,{max(90, int(duration_ms * 0.25))})") + r"\fad(70,120)"
    elif effect == "typewriter":
        base += r"\fad(80,120)"
    else:
        base += r"\fad(100,100)"
    return "{" + base + "}"


def _karaoke_words(words: list[dict[str, Any]], clip_start: float) -> str:
    """Build word-timed ASS karaoke text from Whisper's word timestamps."""
    parts: list[str] = []
    for index, word in enumerate(words):
        raw = str(word.get("word", ""))
        if not raw:
            continue
        start = max(0.0, float(word.get("start", clip_start)) - clip_start)
        end = max(start + 0.03, float(word.get("end", start + 0.15)) - clip_start)
        duration_cs = max(1, int(round((end - start) * 100)))
        if index and not raw[:1].isspace():
            parts.append(" ")
        parts.append(f"{{\\k{duration_cs}}}{_ass_escape(raw)}")
    return "".join(parts)


def write_ass_subtitles(
    candidate: dict[str, Any],
    output_dir: Path,
    resolution: str,
    text_overlays: list[dict[str, Any]] | None = None,
    burn_captions: bool = True,
    aspect_ratio: str = "9:16",
) -> str | None:
    """Create one temporary ASS file with transcript captions and manual text overlays."""
    clip_start = float(candidate.get("start", 0.0))
    clip_end = float(candidate.get("end", clip_start))
    overlays = [
        dict(item) for item in (text_overlays or [])
        if float(item.get("end", 0)) > clip_start and float(item.get("start", 0)) < clip_end
    ]
    captions = list(candidate.get("captions") or []) if burn_captions else []
    # If transcript segments have already been promoted to Text Studio layers, avoid
    # burning the same transcript twice.
    if any(str(item.get("source", "")) == "transcript" for item in overlays):
        captions = []
    if not captions and not overlays:
        return None

    width, height = _play_resolution(aspect_ratio, resolution)
    base_font = 54 if str(resolution).lower().startswith("1080") else 38
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "ScaledBorderAndShadow: yes",
        f"PlayResX: {width}", f"PlayResY: {height}", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,{base_font},&H00FFFFFF,&H0000A5FF,&H00101018,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,70,70,150,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for caption in captions:
        absolute_start = float(caption.get("start", clip_start))
        absolute_end = float(caption.get("end", absolute_start + 0.8))
        start = max(0.0, absolute_start - clip_start)
        end = max(start + 0.08, min(clip_end, absolute_end) - clip_start)
        words = list(caption.get("words") or [])
        if words:
            karaoke_parts = []
            for word in words:
                word_start = max(0.0, float(word.get("start", absolute_start)) - clip_start)
                word_end = max(word_start + 0.03, float(word.get("end", word_start + 0.15)) - clip_start)
                duration_cs = max(1, int(round((word_end - word_start) * 100)))
                karaoke_parts.append(f"{{\\k{duration_cs}}}{_ass_escape(word.get('word', ''))}")
            text = " ".join(karaoke_parts)
        else:
            text = _ass_escape(caption.get("text", ""))
        if text.strip():
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{{\\fad(120,120)}}{text}")

    for overlay in overlays:
        absolute_start = float(overlay.get("start", clip_start))
        absolute_end = float(overlay.get("end", clip_end))
        start = max(0.0, absolute_start - clip_start)
        end = max(start + 0.08, min(clip_end, absolute_end) - clip_start)
        text = _ass_escape(overlay.get("text", ""))
        if not text.strip():
            continue
        prefix = _overlay_override(overlay, width, height, base_font)
        words = list(overlay.get("words") or [])
        style_name = str(overlay.get("style", ""))
        word_highlight_styles = {"Karaoke", "Beastly", "Pod P", "Purple Pop", "Mint Impact", "Neon Glow"}
        if words and (style_name in word_highlight_styles or str(overlay.get("animation", "")) == "Typewriter"):
            text = _karaoke_words(words, clip_start)
        elif str(overlay.get("animation", "")) == "Typewriter":
            parts = []
            tokens = str(overlay.get("text", "")).split()
            for word in tokens:
                parts.append(f"{{\\k{max(1, int((end-start)*100/max(1,len(tokens))))}}}{_ass_escape(word)}")
            text = " ".join(parts)
        lines.append(f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{prefix}{text}")

    if len(lines) <= 9:
        return None
    output_dir.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(prefix="clipi_text_", suffix=".ass", dir=output_dir, delete=False)
    path = Path(handle.name)
    try:
        with handle:
            handle.write("\n".join(lines).encode("utf-8"))
        return str(path)
    except Exception:
        path.unlink(missing_ok=True)
        raise

"""Local, speech-aware subject tracking for Clipi Smart Focus Crop.

The tracker combines an optional user-supplied YOLO ONNX model, OpenCV's HOG
pedestrian detector, face detection, mouth-region motion and local speech timing.
No media is uploaded. If no reliable subject is found, it falls back gradually
to motion and then the frame centre rather than jumping to a random location.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any


_YOLO_CACHE: dict[str, tuple[int, int, Any]] = {}
_COCO_LABELS = {
    0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 4: "airplane",
    5: "bus", 6: "train", 7: "truck", 14: "bird", 15: "cat", 16: "dog",
    17: "horse", 18: "sheep", 19: "cow", 20: "elephant", 21: "bear",
    22: "zebra", 23: "giraffe",
}


def crop_upscale_factor(focus_track: dict[str, Any] | None, resolution: str = "1080p") -> float:
    """Estimate enlargement needed for a 9:16 crop at the requested output size."""
    if not focus_track:
        return 1.0
    try:
        crop_width = int(focus_track.get("crop_width_pixels_9_16", 0) or 0)
        output_width = 1080 if str(resolution).lower().startswith("1080") else 720
        return output_width / float(crop_width) if crop_width > 0 else 1.0
    except (TypeError, ValueError, ZeroDivisionError):
        return 1.0


def estimate_center_crop_upscale(
    source_size: tuple[int, int] | None,
    aspect_ratio: str,
    resolution: str = "1080p",
) -> float:
    """Estimate enlargement for a center crop when no detector track is available."""
    if not source_size or str(aspect_ratio) != "9:16":
        return 1.0
    try:
        source_width, source_height = (int(source_size[0]), int(source_size[1]))
        if source_width <= 0 or source_height <= 0:
            return 1.0
        output_width = 1080 if str(resolution).lower().startswith("1080") else 720
        target_ar = 9.0 / 16.0
        source_ar = source_width / float(source_height)
        crop_width = min(source_width, source_height * target_ar) if source_ar > target_ar else source_width
        return output_width / max(1.0, crop_width)
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return 1.0


def crop_quality_warning_needed(
    focus_track: dict[str, Any] | None,
    aspect_ratio: str,
    resolution: str,
    max_upscale: float = 1.45,
) -> bool:
    """Report when a requested crop may look soft; this never changes crop mode."""
    if str(aspect_ratio) != "9:16" or not focus_track:
        return False
    crop_width = int(focus_track.get("crop_width_pixels_9_16", 0) or 0)
    return crop_width > 0 and crop_upscale_factor(focus_track, resolution) > float(max_upscale)


def should_fallback_to_blur_fill(
    focus_track: dict[str, Any] | None,
    aspect_ratio: str,
    resolution: str,
    max_upscale: float = 1.45,
) -> bool:
    """Backward-compatible alias for the crop quality warning predicate.

    Clipi no longer changes a user's explicit Smart Crop choice to Blur Fill;
    callers should treat this as a quality-warning signal only.
    """
    return crop_quality_warning_needed(focus_track, aspect_ratio, resolution, max_upscale)


def _speech_active_at(
    absolute_time: float,
    speech_segments: list[dict[str, Any]] | None,
    audio_samples: list[dict[str, Any]] | None,
) -> tuple[bool, float, str]:
    """Return speech activity, confidence and evidence source for a timestamp."""
    for segment in speech_segments or []:
        try:
            start = float(segment.get("start", 0.0))
            end = float(segment.get("end", start))
            if start - 0.12 <= absolute_time <= end + 0.12 and str(segment.get("text", "")).strip():
                return True, 1.0, "local transcript"
        except (TypeError, ValueError):
            continue

    nearest = None
    nearest_distance = 999.0
    for sample in audio_samples or []:
        try:
            distance = abs(float(sample.get("time", -999.0)) - absolute_time)
            if distance < nearest_distance:
                nearest, nearest_distance = sample, distance
        except (TypeError, ValueError):
            continue
    if nearest is not None and nearest_distance <= 0.42:
        try:
            # voice_like is a lightweight local VAD heuristic, not speech recognition.
            confidence = float(nearest.get("voice_like", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence >= 0.5:
            return True, min(0.72, confidence), "local audio activity"
    return False, 0.0, "none"


def _load_yolo_person_model(cv2, model_path: str | None):
    if not model_path:
        return None
    try:
        path = Path(model_path).expanduser().resolve()
        if not path.is_file() or path.suffix.lower() != ".onnx":
            return None
        stat = path.stat()
        mtime = stat.st_mtime_ns
        size = stat.st_size
        key = str(path)
        cached = _YOLO_CACHE.get(key)
        if cached and cached[0] == mtime and cached[1] == size:
            return cached[2]
        net = cv2.dnn.readNetFromONNX(str(path))
        # Use an explicit, predictable OpenCV CPU backend. This avoids hidden
        # backend selection differences between machines and leaves Quick Sync
        # available to FFmpeg for the actual video encoder.
        try:
            net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
            net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        except Exception:
            pass
        _YOLO_CACHE[key] = (mtime, size, net)
        return net
    except Exception:
        return None


def _detect_yolo(cv2, np, net, frame) -> list[dict[str, Any]]:
    """Decode common YOLOv5/YOLOv8 COCO ONNX outputs (640px letterbox)."""
    if net is None:
        return []
    height, width = frame.shape[:2]
    size = 640
    scale = min(size / max(1, width), size / max(1, height))
    resized_w = max(1, int(round(width * scale)))
    resized_h = max(1, int(round(height * scale)))
    resized = cv2.resize(frame, (resized_w, resized_h), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    pad_x = (size - resized_w) // 2
    pad_y = (size - resized_h) // 2
    canvas[pad_y:pad_y + resized_h, pad_x:pad_x + resized_w] = resized
    blob = cv2.dnn.blobFromImage(canvas, 1.0 / 255.0, (size, size), swapRB=True, crop=False)
    net.setInput(blob)
    raw = net.forward()
    if isinstance(raw, (tuple, list)):
        raw = raw[0]
    output = np.asarray(raw)
    output = np.squeeze(output)
    if output.ndim != 2:
        return []
    # YOLOv8 exports commonly arrive as [84, N]; YOLOv5 as [N, 85].
    if output.shape[0] in (84, 85, 86) and output.shape[1] > output.shape[0]:
        output = output.T
    if output.shape[1] < 6:
        return []

    boxes: list[list[int]] = []
    scores: list[float] = []
    class_ids: list[int] = []
    coords = output[:, :4]
    normalized = bool(coords.size and float(np.nanmax(np.abs(coords))) <= 2.0)
    for row in output:
        if output.shape[1] >= 85:
            objectness = float(row[4])
            class_scores = row[5:]
            class_id = int(np.argmax(class_scores))
            confidence = objectness * float(class_scores[class_id])
        else:
            class_scores = row[4:]
            class_id = int(np.argmax(class_scores))
            confidence = float(class_scores[class_id])
        if not math.isfinite(confidence) or confidence < 0.28:
            continue
        cx, cy, bw, bh = [float(value) for value in row[:4]]
        if normalized:
            cx, bw = cx * size, bw * size
            cy, bh = cy * size, bh * size
        x1 = (cx - bw / 2.0 - pad_x) / scale
        y1 = (cy - bh / 2.0 - pad_y) / scale
        x2 = (cx + bw / 2.0 - pad_x) / scale
        y2 = (cy + bh / 2.0 - pad_y) / scale
        x1 = max(0, min(width - 1, int(round(x1))))
        y1 = max(0, min(height - 1, int(round(y1))))
        x2 = max(x1 + 1, min(width, int(round(x2))))
        y2 = max(y1 + 1, min(height, int(round(y2))))
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        boxes.append([x1, y1, x2 - x1, y2 - y1])
        scores.append(confidence)
        class_ids.append(class_id)

    if not boxes:
        return []
    try:
        indices = cv2.dnn.NMSBoxes(boxes, scores, 0.28, 0.45)
        indices = [int(item[0] if isinstance(item, (tuple, list, np.ndarray)) else item) for item in indices]
    except Exception:
        indices = list(range(len(boxes)))
    detections = []
    for index in indices[:30]:
        x, y, w, h = boxes[index]
        class_id = class_ids[index]
        detections.append({
            "x1": float(x), "y1": float(y), "x2": float(x + w), "y2": float(y + h),
            "confidence": float(scores[index]), "class_id": class_id,
            "label": _COCO_LABELS.get(class_id, f"object {class_id}"),
        })
    return detections


def analyze_focus_track(
    video_path: str,
    start: float,
    end: float,
    max_samples: int = 42,
    speech_segments: list[dict[str, Any]] | None = None,
    audio_samples: list[dict[str, Any]] | None = None,
    person_model_path: str | None = None,
) -> dict[str, Any] | None:
    """Return a smoothed crop path guided by people, faces, speech and motion.

    `speech_segments` and `audio_samples` use absolute source-video timestamps.
    The voice signal is used as a timing cue; a visible face is selected as the
    speaker only when mouth-region motion also supports it.
    """
    try:
        import cv2
        import numpy as np
    except Exception:
        return None

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        return None
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 30.0)
        duration = max(0.0, float(end) - float(start))
        if width < 2 or height < 2 or duration <= 0:
            return None

        sample_count = min(max(2, int(max_samples)), max(2, int(math.ceil(duration * 1.2)) + 1))
        sample_times = [duration * index / (sample_count - 1) for index in range(sample_count)]
        max_width = 640
        scale = min(1.0, max_width / width)
        small_width = max(2, int(round(width * scale)))
        small_height = max(2, int(round(height * scale)))

        face_detector = None
        try:
            candidate = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            if not candidate.empty():
                face_detector = candidate
        except Exception:
            face_detector = None

        yolo_net = _load_yolo_person_model(cv2, person_model_path)
        hog = None
        if yolo_net is None:
            try:
                hog = cv2.HOGDescriptor()
                hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            except Exception:
                hog = None

        points: list[dict[str, Any]] = []
        previous_gray = None
        previous_faces: list[tuple[float, float, Any]] = []
        smoothed_x = width / 2.0
        smoothed_y = height / 2.0
        face_samples = 0
        person_samples = 0
        object_samples = 0
        motion_samples = 0
        speech_guided_samples = 0
        detector_method = "YOLO ONNX" if yolo_net is not None else ("OpenCV HOG" if hog is not None else "face/motion")

        for local_time in sample_times:
            absolute_time = max(0.0, float(start) + local_time)
            capture.set(cv2.CAP_PROP_POS_MSEC, absolute_time * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            frame = cv2.resize(frame, (small_width, small_height), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            speech_active, speech_confidence, speech_source = _speech_active_at(
                absolute_time, speech_segments, audio_samples
            )

            faces: list[tuple[int, int, int, int, Any]] = []
            if face_detector is not None:
                try:
                    raw_faces = face_detector.detectMultiScale(
                        gray, scaleFactor=1.10, minNeighbors=4, minSize=(20, 20)
                    )
                    for fx, fy, fw, fh in raw_faces:
                        mx, my = fx + int(fw * 0.18), fy + int(fh * 0.55)
                        mw, mh = max(3, int(fw * 0.64)), max(3, int(fh * 0.32))
                        mx = max(0, min(small_width - 1, mx))
                        my = max(0, min(small_height - 1, my))
                        mouth = gray[my:min(small_height, my + mh), mx:min(small_width, mx + mw)]
                        if mouth.size:
                            mouth = cv2.resize(mouth, (24, 12), interpolation=cv2.INTER_AREA)
                        faces.append((int(fx), int(fy), int(fw), int(fh), mouth))
                except Exception:
                    faces = []

            current_face_history = [(fx + fw / 2.0, fy + fh / 2.0, mouth)
                                    for fx, fy, fw, fh, mouth in faces if mouth is not None]
            face_options = []
            for face in faces:
                fx, fy, fw, fh, mouth = face
                face_area = float(fw * fh) / max(1.0, small_width * small_height)
                face_size = min(1.0, face_area / 0.035)
                face_center_x = fx + fw / 2.0
                face_center_y = fy + fh / 2.0
                center_bias = 1.0 - min(1.0, abs(face_center_x - small_width / 2.0) / max(1.0, small_width / 2.0))
                mouth_motion = 0.0
                best_distance = 999999.0
                for old_x, old_y, old_mouth in previous_faces:
                    distance = (face_center_x - old_x) ** 2 + (face_center_y - old_y) ** 2
                    if distance < best_distance:
                        best_distance = distance
                        if old_mouth is not None and mouth is not None and best_distance <= (max(small_width, small_height) * 0.12) ** 2:
                            mouth_motion = min(1.0, float(np.mean(cv2.absdiff(mouth, old_mouth))) / 48.0)
                speaker_score = 0.52 * mouth_motion + 0.28 * face_size + 0.20 * center_bias
                face_options.append({
                    "x": face_center_x, "y": face_center_y,
                    "score": speaker_score, "mouth_motion": mouth_motion,
                    "bbox": [fx, fy, fx + fw, fy + fh],
                })
            face_samples += len(faces)

            detections = _detect_yolo(cv2, np, yolo_net, frame) if yolo_net is not None else []
            if yolo_net is None and hog is not None:
                try:
                    rects, weights = hog.detectMultiScale(
                        frame, winStride=(8, 8), padding=(8, 8), scale=1.045
                    )
                    for index, (px, py, pw, ph) in enumerate(rects[:12]):
                        confidence = float(weights[index]) if len(weights) > index else 0.5
                        detections.append({
                            "x1": float(px), "y1": float(py), "x2": float(px + pw), "y2": float(py + ph),
                            "confidence": max(0.25, min(1.0, confidence)),
                            "class_id": 0, "label": "person",
                        })
                except Exception:
                    pass

            people = [item for item in detections if int(item.get("class_id", -1)) == 0]
            objects = [item for item in detections if int(item.get("class_id", -1)) != 0]
            person_samples += len(people)
            object_samples += len(objects)
            target_x = small_width / 2.0
            target_y = small_height / 2.0
            selected_kind = "center fallback"
            selected_score = 0.0

            if speech_active and face_options:
                # Voice determines *when* to look for a speaker. Mouth motion is
                # the visual cue used to select among visible faces.
                selected = max(face_options, key=lambda item: item["score"])
                target_x, target_y = selected["x"], selected["y"]
                selected_kind = "speaking face" if selected["mouth_motion"] >= 0.08 else "visible face during speech"
                selected_score = selected["score"] * max(0.55, speech_confidence)
                speech_guided_samples += 1
            elif people:
                previous_x = smoothed_x * scale
                previous_y = smoothed_y * scale
                def person_score(item):
                    bw = max(1.0, item["x2"] - item["x1"])
                    bh = max(1.0, item["y2"] - item["y1"])
                    area = min(1.0, (bw * bh) / max(1.0, small_width * small_height * 0.22))
                    center_x = (item["x1"] + item["x2"]) / 2.0
                    center_y = (item["y1"] + item["y2"]) / 2.0
                    center = 1.0 - min(1.0, abs(center_x - small_width / 2) / max(1.0, small_width / 2))
                    distance = math.hypot(center_x - previous_x, center_y - previous_y)
                    continuity = 1.0 - min(1.0, distance / max(1.0, math.hypot(small_width, small_height) * 0.42))
                    return (
                        0.42 * area
                        + 0.20 * float(item.get("confidence", 0.5))
                        + 0.13 * center
                        + 0.25 * continuity
                    )
                chosen = max(people, key=person_score)
                contained_faces = [face for face in face_options
                                   if chosen["x1"] <= face["x"] <= chosen["x2"] and chosen["y1"] <= face["y"] <= chosen["y2"]]
                if contained_faces:
                    chosen_face = max(contained_faces, key=lambda item: item["score"])
                    target_x, target_y = chosen_face["x"], chosen_face["y"]
                    selected_kind = "tracked person + face"
                else:
                    target_x = (chosen["x1"] + chosen["x2"]) / 2.0
                    target_y = chosen["y1"] + (chosen["y2"] - chosen["y1"]) * 0.34
                    selected_kind = "tracked person"
                selected_score = person_score(chosen)
            elif face_options:
                selected = max(face_options, key=lambda item: item["score"])
                target_x, target_y = selected["x"], selected["y"]
                selected_kind = "tracked face"
                selected_score = selected["score"]
            elif objects:
                previous_x = smoothed_x * scale
                previous_y = smoothed_y * scale
                def object_score(item):
                    center_x = (item["x1"] + item["x2"]) / 2.0
                    center_y = (item["y1"] + item["y2"]) / 2.0
                    area = (item["x2"] - item["x1"]) * (item["y2"] - item["y1"])
                    distance = math.hypot(center_x - previous_x, center_y - previous_y)
                    continuity = 1.0 - min(1.0, distance / max(1.0, math.hypot(small_width, small_height) * 0.42))
                    return area * float(item.get("confidence", 0.5)) * (0.55 + 0.45 * continuity)
                chosen = max(objects, key=object_score)
                target_x = (chosen["x1"] + chosen["x2"]) / 2.0
                target_y = (chosen["y1"] + chosen["y2"]) / 2.0
                selected_kind = f"tracked {chosen.get('label', 'object')}"
                selected_score = float(chosen.get("confidence", 0.5))
            elif previous_gray is not None:
                difference = cv2.absdiff(gray, previous_gray)
                _, mask = cv2.threshold(difference, 22, 255, cv2.THRESH_BINARY)
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
                count, _labels, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
                choices = []
                for component in range(1, count):
                    area = int(stats[component, cv2.CC_STAT_AREA])
                    if 0.003 * small_width * small_height <= area <= 0.40 * small_width * small_height:
                        choices.append((area, component))
                if choices:
                    _area, selected = max(choices)
                    motion_x, motion_y = centers[selected]
                    target_x = 0.72 * (small_width / 2.0) + 0.28 * float(motion_x)
                    target_y = 0.78 * (small_height / 2.0) + 0.22 * float(motion_y)
                    selected_kind = "motion fallback"
                    selected_score = 0.25
                    motion_samples += 1

            previous_gray = gray
            previous_faces = current_face_history
            source_x = target_x / scale
            source_y = target_y / scale
            # Follow smoothly but retain the last valid subject during brief detector dropouts.
            alpha = 0.34 if selected_kind == "center fallback" else 0.46
            smoothed_x = (1.0 - alpha) * smoothed_x + alpha * source_x
            smoothed_y = (1.0 - alpha) * smoothed_y + alpha * source_y
            points.append({
                "time": float(local_time),
                "x": float(min(width, max(0.0, smoothed_x))),
                "y": float(min(height, max(0.0, smoothed_y))),
                "kind": selected_kind,
                "score": float(selected_score),
                "speech_active": bool(speech_active),
                "speech_source": speech_source,
            })

        if not points:
            return None
        source_ar = width / max(1.0, height)
        # Portrait crops from landscape sources can be a severe upscale. Report
        # the actual pixel budget so the UI can recommend Blur Fill when needed.
        crop_width = min(width, int(round(height * (1080 / 1920)))) if source_ar > (9 / 16) else width
        crop_width = max(2, crop_width)
        upscale_factor_1080 = 1080.0 / crop_width
        if person_samples and yolo_net is not None:
            method = "local YOLO person + speech-aware face tracking"
        elif object_samples and yolo_net is not None:
            method = "local YOLO object tracking"
        elif person_samples:
            method = "OpenCV HOG person + speech-aware face tracking"
        elif face_samples:
            method = "face + local speech/mouth-motion tracking"
        elif motion_samples:
            method = "center-biased motion fallback"
        else:
            method = "center fallback"
        return {
            "width": width,
            "height": height,
            "fps": fps,
            "points": points,
            "face_samples": face_samples,
            "person_samples": person_samples,
            "object_samples": object_samples,
            "motion_samples": motion_samples,
            "speech_guided_samples": speech_guided_samples,
            "detector": detector_method,
            "method": method,
            "crop_width_pixels_9_16": crop_width,
            "upscale_factor_1080_9_16": round(upscale_factor_1080, 2),
            "quality_warning": upscale_factor_1080 > 1.45,
        }
    except Exception:
        return None
    finally:
        capture.release()

"""Optional, local-only transcript semantics for Clipi highlight ranking.

The model is supplied by the user and loaded from a local directory only.
Clipi never downloads model weights or sends transcript text to a remote API.
A zero-shot NLI model (for example a locally stored BART-MNLI model) is needed.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

LABELS = (
    "exciting",
    "funny or humorous",
    "emotional or heartfelt",
    "surprising or unexpected",
    "informative or educational",
    "storytelling or personal experience",
    "action-oriented or energetic",
)

_PIPELINE_CACHE: dict[str, Any] = {}


def validate_semantic_model_directory(model_path: str) -> tuple[bool, str]:
    """Check that a local Hugging Face model folder is present and readable."""
    if not str(model_path or "").strip():
        return False, "Select a local zero-shot classification model folder first."
    path = Path(model_path).expanduser()
    if not path.is_dir():
        return False, "The selected local semantic model folder does not exist."
    if not (path / "config.json").is_file():
        return False, "The model folder must contain config.json."
    weights = any((path / name).is_file() for name in (
        "model.safetensors", "pytorch_model.bin", "pytorch_model-00001-of-00002.bin",
        "model.safetensors.index.json", "pytorch_model.bin.index.json",
    ))
    if not weights:
        return False, "The model folder does not contain recognized local model weights."
    return True, "Local semantic model files found. Inference will run offline on this PC."


def _pipeline_for_local_model(model_path: str):
    path = Path(model_path).expanduser().resolve()
    valid, message = validate_semantic_model_directory(str(path))
    if not valid:
        raise ValueError(message)
    config_stat = (path / "config.json").stat()
    model_files = [path / "config.json"]
    model_files.extend(sorted(path.glob("*.safetensors")))
    model_files.extend(sorted(path.glob("pytorch_model*.bin")))
    model_files.extend(sorted(path.glob("*.index.json")))
    file_fingerprints = []
    for model_file in model_files:
        if model_file.is_file():
            stat = model_file.stat()
            file_fingerprints.append(f"{model_file.name}:{stat.st_size}:{stat.st_mtime_ns}")
    cache_key = f"{path}|" + "|".join(file_fingerprints)
    if cache_key in _PIPELINE_CACHE:
        return _PIPELINE_CACHE[cache_key]

    try:
        from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline
    except Exception as exc:
        raise RuntimeError(
            "Local semantic AI needs the optional 'transformers' and 'torch' packages. "
            "Install the optional requirements, then restart Clipi."
        ) from exc

    # All model loading is explicitly local-only. No model ID is resolved online.
    tokenizer = AutoTokenizer.from_pretrained(
        str(path), local_files_only=True, trust_remote_code=False,
    )
    model = AutoModelForSequenceClassification.from_pretrained(
        str(path), local_files_only=True, trust_remote_code=False,
    )
    try:
        import torch
        torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
    except Exception:
        pass
    classifier = pipeline(
        "zero-shot-classification", model=model, tokenizer=tokenizer, device=-1,
    )
    _PIPELINE_CACHE.clear()
    _PIPELINE_CACHE[cache_key] = classifier
    return classifier


def classify_transcript_windows(
    texts: list[str],
    model_path: str,
    cancel=None,
) -> list[dict[str, Any]]:
    """Classify transcript windows using a user-selected local NLI model."""
    cleaned = [str(text or "").strip()[:2400] for text in texts]
    if not cleaned:
        return []
    classifier = _pipeline_for_local_model(model_path)
    raw_results = []
    # Small batches bound peak CPU memory when the user asks for many clips.
    for offset in range(0, len(cleaned), 8):
        if cancel and cancel():
            raise InterruptedError("Semantic highlight ranking cancelled.")
        batch_results = classifier(
            cleaned[offset:offset + 8],
            candidate_labels=list(LABELS),
            multi_label=True,
            truncation=True,
        )
        if isinstance(batch_results, dict):
            batch_results = [batch_results]
        raw_results.extend(batch_results)
    results: list[dict[str, Any]] = []
    for result in raw_results:
        labels = [str(label) for label in result.get("labels", [])]
        scores = [float(score) for score in result.get("scores", [])]
        score_map = {label: max(0.0, min(1.0, score)) for label, score in zip(labels, scores)}
        best_label = max(score_map, key=score_map.get) if score_map else ""
        results.append({
            "label": best_label,
            "score": score_map.get(best_label, 0.0),
            "labels": score_map,
        })
    return results

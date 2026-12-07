"""Model root scanning and required-file checks."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .util import now_iso

MODEL_EXTS = {".safetensors", ".gguf", ".bin", ".pt", ".ckpt"}
ROLE_DIRS: dict[str, tuple[str, ...]] = {
    "diffusion": ("diffusion_models",),
    "text_encoder": ("text_encoders", "text_encoder"),
    "vae": ("vae",),
    "lora": ("loras", "lora"),
    "refmod": ("refmods",),
}
ROLE_LABELS = {
    "diffusion": "DiT / Checkpoint",
    "text_encoder": "文本编码器",
    "vae": "VAE",
    "lora": "LoRA",
    "refmod": "RefMod",
}
_PRECISION = re.compile(r"(nvfp4a8|nvfp4|w4a8|w4a4|int4|int8|bf16|fp16|fp32)", re.I)


def infer_precision(name: str) -> str:
    match = _PRECISION.search(name or "")
    return match.group(1).lower() if match else ""


def infer_quant(name: str) -> str:
    precision = infer_precision(name)
    if precision in {"int4", "w4a8"}:
        return "w4a8"
    if precision in {"nvfp4", "nvfp4a8"}:
        return "nvfp4"
    return ""


def scan_models(root: Path) -> dict[str, Any]:
    root = Path(root).expanduser()
    roles: dict[str, list[dict[str, Any]]] = {key: [] for key in ROLE_DIRS}
    seen: set[str] = set()
    if root.is_dir():
        for role, dirnames in ROLE_DIRS.items():
            for dirname in dirnames:
                base = root / dirname
                if not base.is_dir():
                    continue
                for path in base.rglob("*"):
                    if not path.is_file() or path.suffix.lower() not in MODEL_EXTS:
                        continue
                    if path.name.startswith("."):
                        continue
                    try:
                        resolved = str(path.resolve()).lower()
                    except OSError:
                        continue
                    if resolved in seen:
                        continue
                    seen.add(resolved)
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    roles[role].append(
                        {
                            "name": path.name,
                            "relPath": path.relative_to(root).as_posix(),
                            "path": str(path),
                            "role": role,
                            "sizeBytes": stat.st_size,
                            "precision": infer_precision(path.name),
                            "quant": infer_quant(path.name),
                            "modifiedAt": time.strftime(
                                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)
                            ),
                        }
                    )
    for items in roles.values():
        items.sort(key=lambda item: item["name"].lower())
    count = sum(len(items) for items in roles.values())
    total = sum(item["sizeBytes"] for items in roles.values() for item in items)
    return {
        "root": str(root),
        "exists": root.is_dir(),
        "scannedAt": now_iso(),
        "roles": roles,
        "roleLabels": ROLE_LABELS,
        "count": count,
        "totalBytes": total,
    }


class ModelCatalog:
    def __init__(self, root_provider: Callable[[], Path], ttl: float = 10.0) -> None:
        self._root_provider = root_provider
        self._ttl = ttl
        self._lock = threading.Lock()
        self._data: dict[str, Any] | None = None
        self._at = 0.0

    def scan(self, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            if not refresh and self._data is not None and now - self._at < self._ttl:
                return self._data
            self._data = scan_models(Path(self._root_provider()))
            self._at = now
            return self._data


def find_model(
    catalog: dict[str, Any] | None, value: str, role: str | None = None
) -> dict[str, Any] | None:
    needle = str(value or "").strip()
    if not needle or catalog is None:
        return None
    path = Path(needle).expanduser()
    if path.is_file():
        return {
            "name": path.name,
            "path": str(path),
            "role": role or "",
            "sizeBytes": path.stat().st_size,
            "precision": infer_precision(path.name),
            "quant": infer_quant(path.name),
        }
    roles = catalog.get("roles") or {}
    candidates: list[dict[str, Any]]
    if role and role in roles:
        candidates = list(roles[role])
    else:
        candidates = [item for items in roles.values() for item in items]
    lowered = needle.lower()
    for item in candidates:
        if item["name"].lower() == lowered or str(item.get("relPath", "")).lower() == lowered:
            return item
    for item in candidates:
        if item["name"].lower() == Path(needle).name.lower():
            return item
    return None


def missing_models(
    spec: dict[str, Any], catalog: dict[str, Any] | None
) -> list[dict[str, Any]]:
    if catalog is None:
        return []
    missing: list[dict[str, Any]] = []
    model = spec.get("model") or {}
    checkpoint = str(model.get("checkpoint") or "").strip()
    preset = str(model.get("preset") or "").strip()
    if not checkpoint and not preset:
        missing.append(
            {
                "field": "model.checkpoint",
                "value": "",
                "role": "diffusion",
                "label": "未选择 checkpoint 或 preset",
            }
        )
    elif checkpoint and find_model(catalog, checkpoint, "diffusion") is None:
        missing.append(
            {
                "field": "model.checkpoint",
                "value": checkpoint,
                "role": "diffusion",
                "label": checkpoint,
            }
        )
    for index, lora in enumerate(model.get("loras") or []):
        path = str(lora.get("path") or "").strip()
        if not path or path == "none":
            continue
        if find_model(catalog, path, "lora") is None:
            missing.append(
                {
                    "field": f"model.loras.{index}.path",
                    "value": path,
                    "role": "lora",
                    "label": path,
                }
            )
    dwd = str(model.get("dwdAdapter") or "").strip()
    if dwd and find_model(catalog, dwd) is None:
        missing.append(
            {"field": "model.dwdAdapter", "value": dwd, "role": "diffusion", "label": dwd}
        )
    image_vae = str(model.get("imageVae") or "").strip()
    if image_vae and image_vae not in {"auto", "off"} and find_model(catalog, image_vae, "vae") is None:
        missing.append(
            {"field": "model.imageVae", "value": image_vae, "role": "vae", "label": image_vae}
        )
    return missing

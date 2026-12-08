"""Model root scanning and required-file checks."""

from __future__ import annotations

import json
import re
import struct
import threading
import time
from pathlib import Path
from typing import Any, Callable, Sequence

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

# Filenames the engine opens by fixed name (extracted from tela.exe). It does not
# glob or fuzzy-match, and it never recurses, so a role is only usable when one
# of these names sits directly in the role directory of the primary root.
#
# The video VAE entry is the *decoder*: `minimax_h3_video_vae_fp16.safetensors`
# is only used for encoding, and a root holding just that fails with
# "video VAE decoder not found" once sampling finishes. Verified by rendering.
ENGINE_FIXED_ASSETS: dict[str, tuple[str, ...]] = {
    "text_encoder": ("qwen3vl_32b_minimax_h3_int8_convrot.safetensors",),
    "vae": ("minimax_h3_video_vae_int8_convrot.safetensors",),
}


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


# tela's int8 loader accepts exactly one quant descriptor. ComfyUI stores it as
# the payload of per-layer ``*.comfy_quant`` tensors (not file metadata), so the
# check has to read those tiny tensors — a few hundred bytes each.
TELA_QUANT_DESCRIPTORS = ("int8_tensorwise",)


def read_dit_compat(path: Path) -> bool | None:
    """Whether this checkpoint is a DiT the tela engine can load.

    Reads the safetensors header plus the small ``comfy_quant`` payloads
    (~0.7 ms per file), never the weights. Two independent requirements:

    * ``adaln_t_table`` must exist — ComfyUI-native exports of the same family
      carry ``time_embedder`` instead and die with
      ``no tensor model.diffusion_model.adaln_t_table``;
    * every ``comfy_quant`` descriptor must be one tela understands. A file can
      pass the first test and still be rejected, e.g. Sulphur_3 reports
      ``{"format": "int8_tensorwise", "orig_dtype": ..., "per_row": true}``
      without convrot, which fails with
      ``qkv_proj.comfy_quant is not {"format": "int8_tensorwise", "convrot": true,
      "convrot_groupsize": 256}``.

    Returns ``None`` when the file cannot be read (unknown rather than broken),
    so an odd file is never silently hidden.
    """
    try:
        with path.open("rb") as handle:
            raw = handle.read(8)
            if len(raw) < 8:
                return None
            (length,) = struct.unpack("<Q", raw)
            if length <= 0 or length > 64 * 1024 * 1024:
                return None
            header = json.loads(handle.read(length))
            header.pop("__metadata__", None)
            if not (
                "model.diffusion_model.adaln_t_table" in header or "adaln_t_table" in header
            ):
                return False
            data_start = 8 + length
            for key, spec in header.items():
                if not key.endswith("comfy_quant"):
                    continue
                offsets = spec.get("data_offsets") or ()
                if len(offsets) != 2:
                    return False
                start, end = offsets
                size = end - start
                if size <= 0 or size > 4096:
                    return False
                handle.seek(data_start + start)
                text = handle.read(size).rstrip(b"\x00").decode("utf-8", "replace")
                try:
                    descriptor = json.loads(text)
                except ValueError:
                    return False
                if descriptor.get("format") not in TELA_QUANT_DESCRIPTORS:
                    return False
                # tela's int8 path is convrot-based; a non-convrot file (even
                # with a matching format string) is rejected at load time.
                if not descriptor.get("convrot"):
                    return False
    except (OSError, ValueError, struct.error):
        return None
    return True


def _normalise_roots(roots: Path | str | Sequence[Path | str]) -> list[Path]:
    """Return the requested model roots, deduped, primary first.

    A single path stays a single path so every existing caller keeps working;
    a sequence lets the caller merge the writable root with a borrowed tree
    (ComfyUI) whose models the engine can still be pointed at by absolute path.
    """
    raw = [roots] if isinstance(roots, (str, Path)) else list(roots or [])
    result: list[Path] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        path = Path(text).expanduser()
        key = str(path).rstrip("\\/").lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(path)
    return result or [Path("").expanduser()]


def scan_models(roots: Path | str | Sequence[Path | str]) -> dict[str, Any]:
    """Scan one or more model roots, grouping every hit by role.

    ``root`` stays the primary (first) root: it is the one the engine reads by
    relative name via ``TELA_MODELS``. Extra roots contribute entries too, and
    each entry records the ``root`` it came from so the UI can tell them apart
    and the caller can pass an absolute path to the engine.
    """
    root_list = _normalise_roots(roots)
    primary = root_list[0]
    roles: dict[str, list[dict[str, Any]]] = {key: [] for key in ROLE_DIRS}
    seen: set[str] = set()
    for index, root in enumerate(root_list):
        if not root.is_dir():
            continue
        is_primary = index == 0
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
                    entry = {
                        "name": path.name,
                        "relPath": path.relative_to(root).as_posix(),
                        "path": str(path),
                        "root": str(root),
                        "isPrimary": is_primary,
                        # The scan is recursive (rglob) so the asset page can
                        # show everything that exists, but the engine only
                        # ever opens ``<root>/<role dir>/<name>`` — one level,
                        # no recursion, primary root only. Record that here so
                        # readiness, validation and the dropdown all share one
                        # definition instead of re-parsing relPath.
                        "engineResolvable": is_primary
                        and path.relative_to(root).as_posix().count("/") == 1,
                        "role": role,
                        "sizeBytes": stat.st_size,
                        "precision": infer_precision(path.name),
                        "quant": infer_quant(path.name),
                        "modifiedAt": time.strftime(
                            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(stat.st_mtime)
                        ),
                    }
                    if role == "diffusion":
                        # Cheap header-only check (~0.7 ms) so the dropdown can
                        # avoid offering checkpoints the engine cannot load at
                        # all; without it the user only finds out from a failed
                        # job ("no tensor ...adaln_t_table").
                        entry["engineLoadable"] = read_dit_compat(path)
                    roles[role].append(entry)
    for items in roles.values():
        # Primary-root entries win the bare-name lookup in ``find_model``, so
        # they must sort first; the name order inside each group stays stable.
        items.sort(key=lambda item: (0 if item["isPrimary"] else 1, item["name"].lower()))
    count = sum(len(items) for items in roles.values())
    total = sum(item["sizeBytes"] for items in roles.values() for item in items)
    return {
        "root": str(primary),
        "roots": [str(root) for root in root_list],
        "exists": any(root.is_dir() for root in root_list),
        "scannedAt": now_iso(),
        "roles": roles,
        "roleLabels": ROLE_LABELS,
        "count": count,
        "totalBytes": total,
    }


class ModelCatalog:
    def __init__(
        self, root_provider: Callable[[], Path | Sequence[Path]], ttl: float = 10.0
    ) -> None:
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
            self._data = scan_models(self._root_provider())
            self._at = now
            return self._data


def find_model(
    catalog: dict[str, Any] | None, value: str, role: str | None = None
) -> dict[str, Any] | None:
    needle = str(value or "").strip()
    if not needle or catalog is None:
        return None
    roles = catalog.get("roles") or {}
    candidates: list[dict[str, Any]]
    if role and role in roles:
        candidates = list(roles[role])
    else:
        candidates = [item for items in roles.values() for item in items]

    # Prefer the catalog entry over a synthetic dict: entries carry the scan
    # metadata (engineResolvable / engineLoadable / isPrimary) that callers and
    # validation rely on. Matching on the absolute path covers every value the
    # dropdown writes, including borrowed roots.
    path = Path(needle).expanduser()
    if path.is_absolute() or path.drive:
        target = str(path).lower()
        for item in candidates:
            if str(item.get("path", "")).lower() == target:
                return item

    lowered = needle.lower()
    for item in candidates:
        if item["name"].lower() == lowered or str(item.get("relPath", "")).lower() == lowered:
            return item
    for item in candidates:
        if item["name"].lower() == Path(needle).name.lower():
            return item
    if path.is_file():
        # Not in any scanned root, but the file exists: describe it minimally.
        try:
            return {
                "name": path.name,
                "path": str(path),
                "role": role or "",
                "sizeBytes": path.stat().st_size,
                "precision": infer_precision(path.name),
                "quant": infer_quant(path.name),
            }
        except OSError:
            return None
    return None


def _engine_can_resolve(catalog: dict[str, Any], value: str, role: str) -> bool:
    """Whether the engine itself can open this spec value.

    ``--checkpoint`` / ``--lora`` accept an absolute path, but anything relative
    is joined onto ``<TELA_MODELS>/<role dir>/`` with no recursion and without
    searching any secondary root. The catalog merges extra roots for the
    dropdown, so "the catalog has it" no longer implies "the engine finds it".
    """
    text = str(value or "").strip()
    if not text:
        return True
    path = Path(text).expanduser()
    if path.is_absolute() or path.drive:
        return path.is_file()
    root_text = str(catalog.get("root") or "").strip()
    if not root_text:
        return True
    root = Path(root_text).expanduser()
    dirs = ROLE_DIRS.get(role) or tuple(d for names in ROLE_DIRS.values() for d in names)
    return any((root / dirname / text).is_file() for dirname in dirs)


def _unresolvable(
    catalog: dict[str, Any], value: str, role: str, field_name: str, label: str
) -> dict[str, Any] | None:
    """Describe a model value the catalog knows but the engine cannot reach."""
    if find_model(catalog, value, role) is None:
        return {
            "field": field_name,
            "value": value,
            "role": role,
            "label": label,
        }
    if _engine_can_resolve(catalog, value, role):
        return None
    return {
        "field": field_name,
        "value": value,
        "role": role,
        "label": label,
        "reason": "relative",
    }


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
    elif checkpoint:
        problem = _unresolvable(
            catalog, checkpoint, "diffusion", "model.checkpoint", checkpoint
        )
        if problem:
            missing.append(problem)
    for index, lora in enumerate(model.get("loras") or []):
        path = str(lora.get("path") or "").strip()
        if not path or path == "none":
            continue
        problem = _unresolvable(catalog, path, "lora", f"model.loras.{index}.path", path)
        if problem:
            missing.append(problem)
    dwd = str(model.get("dwdAdapter") or "").strip()
    if dwd:
        problem = _unresolvable(catalog, dwd, "diffusion", "model.dwdAdapter", dwd)
        if problem:
            missing.append(problem)
    image_vae = str(model.get("imageVae") or "").strip()
    if image_vae and image_vae not in {"auto", "off"}:
        problem = _unresolvable(catalog, image_vae, "vae", "model.imageVae", image_vae)
        if problem:
            missing.append(problem)
    return missing

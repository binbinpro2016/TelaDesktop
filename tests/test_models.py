from __future__ import annotations

from pathlib import Path

from app.models import ModelCatalog, find_model, missing_models, scan_models
from app.spec import prepare_spec


def _touch(path: Path, size: int = 16) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def test_scan_groups_models_by_role(tmp_path: Path) -> None:
    _touch(tmp_path / "diffusion_models" / "minimax_h3_int4.safetensors")
    _touch(tmp_path / "vae" / "image_vae.safetensors")
    _touch(tmp_path / "loras" / "swap.safetensors")
    catalog = scan_models(tmp_path)
    assert catalog["count"] == 3
    assert catalog["roles"]["diffusion"][0]["precision"] == "int4"
    assert catalog["roles"]["diffusion"][0]["quant"] == "w4a8"


def test_find_model_matches_name_and_absolute_path(tmp_path: Path) -> None:
    model = _touch(tmp_path / "diffusion_models" / "h3.safetensors")
    catalog = scan_models(tmp_path)
    assert find_model(catalog, "h3.safetensors", "diffusion")["path"] == str(model)
    assert find_model(catalog, str(model), "diffusion")["name"] == "h3.safetensors"


def test_missing_models_reports_checkpoint_lora_and_vae(tmp_path: Path) -> None:
    catalog = scan_models(tmp_path)
    spec, _ = prepare_spec(
        {
            "mode": "image-16mp",
            "model": {
                "checkpoint": "missing_dit.safetensors",
                "loras": [{"path": "missing_lora.safetensors"}],
                "imageVae": "missing_vae.safetensors",
            },
        }
    )
    missing = missing_models(spec, catalog)
    fields = {item["field"] for item in missing}
    assert fields == {"model.checkpoint", "model.loras.0.path", "model.imageVae"}


def test_model_catalog_reuses_cache(tmp_path: Path) -> None:
    catalog = ModelCatalog(lambda: tmp_path)
    first = catalog.scan()
    second = catalog.scan()
    assert first is second
    _touch(tmp_path / "loras" / "new.safetensors")
    refreshed = catalog.scan(refresh=True)
    assert refreshed["count"] == 1

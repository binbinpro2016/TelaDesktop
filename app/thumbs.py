"""Thumbnail rendering and disk cache.

Windows shell has no portable image scaler without extra dependencies, so the
GDI+ path is used directly. Cache files are keyed by path + mtime + size: editing
or replacing an output file invalidates its thumbnail automatically.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

THUMB_SIZES = (256, 512)


def render_thumb(path: Path, size: int) -> bytes | None:
    """Downscale an image with GDI+, returning PNG bytes.

    Returns ``None`` when the file is not a decodable image (video, audio,
    unreadable) so the caller can fall back to streaming the original bytes.
    """
    if os.name != "nt":
        return None
    try:
        gdiplus = ctypes.windll.gdiplus
        import tempfile
        from ctypes import wintypes

        class GdiplusStartupInput(ctypes.Structure):
            _fields_ = [
                ("GdiplusVersion", wintypes.UINT),
                ("DebugEventCallback", ctypes.c_void_p),
                ("SuppressBackgroundThread", wintypes.BOOL),
                ("SuppressExternalCodecs", wintypes.BOOL),
            ]

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        gdiplus.GdiplusStartup.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(GdiplusStartupInput),
            ctypes.c_void_p,
        ]
        gdiplus.GdiplusStartup.restype = ctypes.c_long
        gdiplus.GdipCreateBitmapFromFile.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p)]
        gdiplus.GdipCreateBitmapFromFile.restype = ctypes.c_long
        gdiplus.GdipGetImageWidth.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
        gdiplus.GdipGetImageHeight.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
        gdiplus.GdipCreateBitmapFromScan0.restype = ctypes.c_long
        gdiplus.GdipCreateBitmapFromScan0.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gdiplus.GdipGetImageGraphicsContext.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        gdiplus.GdipDrawImageRectI.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        gdiplus.GdipSetInterpolationMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gdiplus.GdipSaveImageToFile.argtypes = [
            ctypes.c_void_p,
            ctypes.c_wchar_p,
            ctypes.POINTER(GUID),
            ctypes.c_void_p,
        ]
        gdiplus.GdipDisposeImage.argtypes = [ctypes.c_void_p]
        gdiplus.GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
        gdiplus.GdiplusShutdown.argtypes = [ctypes.c_void_p]

        token = ctypes.c_void_p()
        startup = GdiplusStartupInput(1, None, False, False)
        if gdiplus.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None) != 0:
            return None
        try:
            image = ctypes.c_void_p()
            if gdiplus.GdipCreateBitmapFromFile(ctypes.c_wchar_p(str(path)), ctypes.byref(image)) != 0:
                return None
            try:
                width = ctypes.c_uint(0)
                height = ctypes.c_uint(0)
                if gdiplus.GdipGetImageWidth(image, ctypes.byref(width)) != 0:
                    return None
                if gdiplus.GdipGetImageHeight(image, ctypes.byref(height)) != 0:
                    return None
                if not width.value or not height.value:
                    return None

                scale = min(size / width.value, size / height.value, 1.0)
                new_w = max(1, int(width.value * scale))
                new_h = max(1, int(height.value * scale))

                thumb = ctypes.c_void_p()
                # PixelFormat32bppARGB == 0x26200A
                if gdiplus.GdipCreateBitmapFromScan0(new_w, new_h, 0, 0x26200A, None, ctypes.byref(thumb)) != 0:
                    return None
                try:
                    graphics = ctypes.c_void_p()
                    if gdiplus.GdipGetImageGraphicsContext(thumb, ctypes.byref(graphics)) != 0:
                        return None
                    try:
                        gdiplus.GdipSetInterpolationMode(graphics, 7)  # HighQualityBicubic
                        if gdiplus.GdipDrawImageRectI(graphics, image, 0, 0, new_w, new_h) != 0:
                            return None
                    finally:
                        gdiplus.GdipDeleteGraphics(graphics)

                    png_clsid = GUID(
                        0x557CF406,
                        0x1A04,
                        0x11D3,
                        (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E),
                    )
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as handle:
                        tmp_path = Path(handle.name)
                    try:
                        if gdiplus.GdipSaveImageToFile(
                            thumb, ctypes.c_wchar_p(str(tmp_path)), ctypes.byref(png_clsid), None
                        ) != 0:
                            return None
                        return tmp_path.read_bytes()
                    finally:
                        tmp_path.unlink(missing_ok=True)
                finally:
                    gdiplus.GdipDisposeImage(thumb)
            finally:
                gdiplus.GdipDisposeImage(image)
        finally:
            gdiplus.GdiplusShutdown(token)
    except Exception:  # noqa: BLE001 - thumbnailing is best effort
        log.debug("thumbnail failed for %s", path, exc_info=True)
        return None


def _cache_key(path: Path, size: int) -> str:
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{size}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def cached_thumb(path: Path, size: int, cache_dir: Path) -> Path | None:
    """Render (or reuse) a thumbnail PNG and return its cache path.

    Returns ``None`` when the file is not a decodable image, so the caller can
    fall back to streaming the original bytes.
    """
    size = max(64, min(int(size or 256), 1024))
    try:
        if not path.is_file():
            return None
        key = _cache_key(path, size)
    except OSError:
        return None

    target = cache_dir / f"{key}.png"
    if target.is_file() and target.stat().st_size > 0:
        return target

    data = render_thumb(path, size)
    if data is None:
        return None

    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError:
        log.debug("thumbnail cache write failed for %s", path, exc_info=True)
        return None
    return target


def prune_cache(cache_dir: Path, keep: int = 4000) -> int:
    """Best-effort cap on cache entries; oldest files go first."""
    try:
        files = sorted(cache_dir.glob("*.png"), key=lambda item: item.stat().st_mtime)
    except OSError:
        return 0
    removed = 0
    for item in files[:-keep] if len(files) > keep else []:
        try:
            item.unlink()
            removed += 1
        except OSError:
            pass
    return removed

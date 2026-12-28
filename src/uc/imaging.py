"""Built-in image fallback converters using Pillow.

Pillow is a core dependency of the app. When the dedicated image backend
(ImageMagick) is missing -- or a pair is not in the matrix -- the engine
uses these converters so common raster-image jobs still work with zero
external tools. ImageMagick remains the preferred path when it is present
(broader format coverage and best fidelity); these are the guaranteed
offline image baseline, mirroring the role :mod:`uc.native` plays for text
and data.

Covered (Pillow core, no extra native libraries):
jpg/jpeg, png, gif, webp, tif/tiff, bmp, ico, tga, ppm.

Not covered, by design:
- avif, heic: need optional Pillow plugins that bundle native libs
  (libavif/libheif); left to ImageMagick.
- jp2 (JPEG 2000): needs OpenJPEG; left to ImageMagick.
- pdf, svg: document/vector formats; need ImageMagick.
- video/audio: need FFmpeg (no image layer applies).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from uc.errors import UCError


class ImagingError(UCError):
    """A built-in Pillow image conversion failed."""

    exit_code = 3


IMAGING_WARNING = (
    "Used the built-in Pillow image conversion (no external image tool "
    "needed). Install ImageMagick for full format coverage and best fidelity."
)


# extension -> PIL format name (Pillow core only; see module docstring)
_FORMATS: dict[str, str] = {
    "bmp": "BMP",
    "gif": "GIF",
    "ico": "ICO",
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "ppm": "PPM",
    "tga": "TGA",
    "tif": "TIFF",
    "tiff": "TIFF",
    "webp": "WEBP",
}


def _norm(ext: str) -> str:
    return ext.lstrip(".").strip().lower()


def supported_extensions() -> list[str]:
    """Sorted source extensions the built-in image layer can read."""
    return sorted(_FORMATS)


def has(source_ext: str, target_ext: str) -> bool:
    """Whether a built-in Pillow conversion exists for the pair."""
    return _norm(source_ext) in _FORMATS and _norm(target_ext) in _FORMATS


def _prepare(img: Image.Image, fmt: str) -> Image.Image:
    """Adjust the image mode for the target format where needed."""
    if fmt == "JPEG" and img.mode != "RGB":
        # JPEG has no alpha channel: flatten transparency onto white.
        if img.mode in ("RGBA", "LA", "PA", "P"):
            rgba = img.convert("RGBA")
            flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            flat.alpha_composite(rgba)
            img = flat.convert("RGB")
        else:
            img = img.convert("RGB")
    return img


def imaging_convert(source: Path, target: Path, source_ext: str, target_ext: str) -> None:
    """Convert an image with Pillow; raises ImagingError on failure."""
    target_fmt = _FORMATS.get(_norm(target_ext))
    if target_fmt is None:
        raise ImagingError(f"no built-in image conversion for {source_ext} -> {target_ext}")
    try:
        with Image.open(source) as img:
            _prepare(img, target_fmt).save(target, format=target_fmt)
    except ImagingError:
        raise
    except Exception as exc:
        raise ImagingError(
            f"built-in {source_ext} -> {target_ext} image conversion failed: {exc}"
        ) from exc

"""Unit tests for resizing and encoding official photos to WebP before storing them."""

from __future__ import annotations

import random
from io import BytesIO

import pytest
from PIL import Image

from doge import loader
from doge.loader import PHOTO_HEIGHT, PHOTO_WIDTH, optimize_photo


def _portrait(width: int, height: int, *, fmt: str = "JPEG", quality: int = 90) -> bytes:
    """A textured portrait-like RGB image (so codecs compress realistic detail, not a flat fill)."""
    rng = random.Random(42)
    pixels = bytes(
        value
        for y in range(height)
        for x in range(width)
        for value in (
            (x * 255 // max(width - 1, 1) + rng.randint(-12, 12)) & 0xFF,
            (y * 255 // max(height - 1, 1) + rng.randint(-12, 12)) & 0xFF,
            ((x + y) * 127 // max(width + height - 2, 1) + rng.randint(-12, 12)) & 0xFF,
        )
    )
    image = Image.frombytes("RGB", (width, height), pixels)
    buf = BytesIO()
    if fmt == "JPEG":
        image.save(buf, format=fmt, quality=quality)
    elif fmt == "WEBP":
        image.save(buf, format=fmt, quality=quality, method=6)
    else:
        image.save(buf, format=fmt)
    return buf.getvalue()


def test_large_square_portrait_is_resized_and_encoded_as_webp() -> None:
    # Mirrors RS 2426 (1268×1264 JPEG Q=50).
    original = _portrait(1268, 1264, fmt="JPEG", quality=50)

    optimized, media_type = optimize_photo(original, "image/jpeg")

    assert media_type == "image/webp"
    assert len(optimized) < len(original)
    with Image.open(BytesIO(optimized)) as out:
        assert out.format == "WEBP"
        assert out.size == (PHOTO_WIDTH, PHOTO_HEIGHT)


def test_ls_sized_jpeg_q100_is_fitted_and_encoded_as_webp() -> None:
    # Mirrors LS samples (156×201 JPEG Q=100).
    original = _portrait(156, 201, fmt="JPEG", quality=100)

    optimized, media_type = optimize_photo(original, "image/jpeg")

    assert media_type == "image/webp"
    assert len(optimized) < len(original)
    with Image.open(BytesIO(optimized)) as out:
        assert out.format == "WEBP"
        assert out.size == (PHOTO_WIDTH, PHOTO_HEIGHT)


def test_tall_portrait_crop_is_biased_toward_the_top() -> None:
    # 152×400: red band at the very top, green middle, blue band at the bottom.
    # A top-biased crop (centering=(0.5, 0.25)) must keep far more red than blue.
    image = Image.new("RGB", (PHOTO_WIDTH, 400), (0, 200, 0))
    image.paste((220, 0, 0), (0, 0, PHOTO_WIDTH, 100))
    image.paste((0, 0, 220), (0, 300, PHOTO_WIDTH, 400))
    buf = BytesIO()
    image.save(buf, format="PNG")

    optimized, media_type = optimize_photo(buf.getvalue(), "image/png")

    assert media_type == "image/webp"
    with Image.open(BytesIO(optimized)) as out:
        assert out.size == (PHOTO_WIDTH, PHOTO_HEIGHT)
        top_pixel = out.convert("RGB").getpixel((PHOTO_WIDTH // 2, 10))
        bottom_pixel = out.convert("RGB").getpixel((PHOTO_WIDTH // 2, PHOTO_HEIGHT - 10))
    assert isinstance(top_pixel, tuple) and isinstance(bottom_pixel, tuple)
    assert top_pixel[0] > 180 and top_pixel[2] < 40  # red retained at top
    assert bottom_pixel[1] > 160 and bottom_pixel[2] < 40  # green, not bottom blue


def test_small_already_optimized_webp_falls_back_to_original() -> None:
    # Encode a tiny solid image at very low quality so re-encoding at Q=82 cannot shrink it.
    image = Image.new("RGB", (16, 16), (120, 140, 160))
    buf = BytesIO()
    image.save(buf, format="WEBP", quality=10, method=6)
    original = buf.getvalue()

    result, media_type = optimize_photo(original, "image/webp")

    assert result is original
    assert media_type == "image/webp"


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (b"\xff\xd8\xffnot-a-real-jpeg", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\ncorrupt", "image/png"),
        (b"", "image/jpeg"),
    ],
)
def test_corrupt_or_stand_in_bytes_fall_back_unchanged(content: bytes, media_type: str) -> None:
    result, result_type = optimize_photo(content, media_type)

    assert result is content
    assert result_type == media_type


def test_exif_orientation_is_applied_before_resizing() -> None:
    # Stored landscape (400×200) with left half red and right half blue, tagged EXIF
    # Orientation=6 (rotate 90° CW to display upright as 200×400 with red on top).
    image = Image.new("RGB", (400, 200), (0, 0, 220))
    image.paste((220, 0, 0), (0, 0, 200, 200))
    exif = Image.Exif()
    exif[274] = 6  # Orientation: Rotate 90 CW
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=95, exif=exif)
    original = buf.getvalue()

    optimized, media_type = optimize_photo(original, "image/jpeg")

    assert media_type == "image/webp"
    with Image.open(BytesIO(optimized)) as out:
        assert out.size == (PHOTO_WIDTH, PHOTO_HEIGHT)
        rgb = out.convert("RGB")
        top = rgb.getpixel((PHOTO_WIDTH // 2, 20))
        bottom = rgb.getpixel((PHOTO_WIDTH // 2, PHOTO_HEIGHT - 20))
    assert isinstance(top, tuple) and isinstance(bottom, tuple)
    assert top[0] > 180 and top[2] < 40  # red is now on top
    assert bottom[2] > 180 and bottom[0] < 40  # blue is now on bottom


def test_oversized_pixel_count_falls_back_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loader, "PHOTO_MAX_PIXELS", 10_000)
    image = Image.new("RGB", (200, 200), (10, 20, 30))
    buf = BytesIO()
    image.save(buf, format="PNG")
    original = buf.getvalue()

    result, media_type = optimize_photo(original, "image/png")

    assert result is original
    assert media_type == "image/png"


def test_transparent_png_preserves_alpha_when_converted_to_webp() -> None:
    image = Image.new("RGBA", (304, 376), (0, 0, 0, 0))
    image.paste((40, 80, 120, 255), (40, 40, 264, 336))
    buf = BytesIO()
    image.save(buf, format="PNG")
    original = buf.getvalue()

    optimized, media_type = optimize_photo(original, "image/png")

    assert media_type == "image/webp"
    assert len(optimized) < len(original)
    with Image.open(BytesIO(optimized)) as out:
        assert out.format == "WEBP"
        assert out.size == (PHOTO_WIDTH, PHOTO_HEIGHT)
        assert "A" in out.mode
        corner = out.convert("RGBA").getpixel((2, 2))
        center = out.convert("RGBA").getpixel((PHOTO_WIDTH // 2, PHOTO_HEIGHT // 2))
    assert isinstance(corner, tuple) and isinstance(center, tuple)
    assert corner[3] == 0
    assert center[3] == 255

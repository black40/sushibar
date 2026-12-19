from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1000
Image.MAX_IMAGE_PIXELS = 40_000_000  # захист від «бомб»: надвеликі зображення відхиляються


def process_photo(data: bytes) -> tuple[bytes, str]:
    """Зменшує фото до MAX_SIDE, враховує поворот із EXIF, прибирає метадані (GPS тощо), зберігає як WebP."""
    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValueError("Не вдалося прочитати зображення")
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = BytesIO()
    img.save(out, "WEBP", quality=82, method=4)
    return out.getvalue(), "image/webp"

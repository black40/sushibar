from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1000
MAX_PIXELS = 40_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # захист від «бомб»: надвеликі зображення відхиляються


def process_photo(data: bytes, max_side: int = MAX_SIDE) -> tuple[bytes, str]:
    """Зменшує фото до max_side, враховує поворот із EXIF, прибирає метадані (GPS тощо), зберігає як WebP."""
    try:
        img = Image.open(BytesIO(data))
        if img.width * img.height > MAX_PIXELS:  # перевіряємо до розкодування: Pillow сам лише попереджає
            raise ValueError("зображення завелике")
        img = ImageOps.exif_transpose(img)
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValueError("Не вдалося прочитати зображення")
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = BytesIO()
    img.save(out, "WEBP", quality=82, method=4)
    return out.getvalue(), "image/webp"

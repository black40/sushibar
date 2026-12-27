from io import BytesIO

import pytest
from PIL import Image
from app.images import process_photo
from app.routes_admin import sniff

@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_image_reencode_resize(mode):
    img = Image.new(mode, (1600, 900), (255, 0, 0))
    src = BytesIO()
    img.save(src, "PNG")
    data, mime = process_photo(src.getvalue(), max_side=400)
    assert mime == "image/webp"
    out = Image.open(BytesIO(data))
    assert max(out.size) <= 400

@pytest.mark.parametrize("raw", [b"", b"not an image", b"\x89PNG\r\n\x1a\ninvalid"])
def test_invalid_image(raw):
    with pytest.raises(ValueError):
        process_photo(raw)

def test_sniff():
    assert sniff(b"\xff\xd8\xffrest") == "image/jpeg"
    assert sniff(b"\x89PNG\r\n\x1a\nrest") == "image/png"
    assert sniff(b"GIF89a") == "image/gif"
    assert sniff(b"RIFF" + b"1234" + b"WEBP") == "image/webp"
    assert sniff(b"<svg></svg>") is None

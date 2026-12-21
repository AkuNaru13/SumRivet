import io
import json
import subprocess

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas

from backend.extraction import extract
from backend.isolation import RUNTIME
from tests.test_validation import SAMPLE


def fixture(fmt: str) -> bytes:
    buf = io.BytesIO()
    if fmt == "PDF":
        doc = Canvas(buf, pagesize=(520, 650), invariant=1)
        for i, line in enumerate(SAMPLE.splitlines()):
            doc.drawString(40, 595 - i * 32, line)
        doc.save()
    else:
        image = Image.new("RGB", (1150, 1150), "white")
        ImageDraw.Draw(image).multiline_text(
            (60, 60),
            SAMPLE,
            font=ImageFont.truetype("arial.ttf", 38),
            fill="black",
            spacing=22,
        )
        image.save(buf, format=fmt)
    return buf.getvalue()


def test_synthetic_inputs() -> None:
    for fmt in ["PDF", "JPEG", "PNG"]:
        result = subprocess.run(
            [str(RUNTIME / "python.exe"), "-IB", "parser.py", "parse"],
            cwd=RUNTIME,
            input=fixture(fmt),
            capture_output=True,
            check=True,
            timeout=45,
        )
        pages = json.loads(result.stdout)
        fields = extract([p["lines"] for p in pages])
        assert fields["total"]["raw"] == "1131.00", pages[0]["lines"]
        assert fields["total"]["page"] == 1
        assert fields["total"]["box"]


@pytest.mark.integration
def test_page_limits() -> None:
    from backend.ingest import unpack
    from backend.isolation import run

    def document(pages: int) -> bytes:
        buf = io.BytesIO()
        doc = Canvas(buf, pagesize=(200, 200))
        for n in range(pages):
            doc.drawString(
                10, 100, "Invoice No: MULTI" if n == 0 else "Page " + str(n + 1)
            )
            doc.showPage()
        doc.save()
        return buf.getvalue()

    fields, images = unpack(run(document(20)))
    assert fields["number"]["raw"] == "MULTI"
    assert len(images) == 20
    with pytest.raises(RuntimeError):
        run(document(21))


@pytest.mark.parametrize("rows,chars", [(501, 10), (1, 501)])
def test_page_limits_never_truncate(rows: int, chars: int) -> None:
    from backend.decode import page_data

    with pytest.raises(ValueError, match="text limits"):
        page_data(Image.new("RGB", (40, 40)), [{"text": "a" * chars}] * rows)


def test_worker_output_boxes() -> None:
    import base64

    from backend.ingest import unpack
    from backend.isolation import BASE

    encoded = base64.b64encode(fixture("PNG")).decode()
    for box in [[True, 0, 1, 1], [0.8, 0.4, 0.3, 0.9], [0, 0, 0.5, 0]]:
        page = {
            "image": encoded,
            "mixed": False,
            "lines": [{"text": "test", "source": "native", "box": box}],
        }
        with pytest.raises(ValueError):
            unpack(json.dumps([page]).encode())
    invalid: list[dict[str, object]] = [
        {},
        {"mixed": 0},
        {"mixed": "false"},
        {"mixed": None},
    ]
    for metadata in invalid:
        with pytest.raises(ValueError, match="Invalid worker page"):
            unpack(json.dumps([{"image": encoded, "lines": [], **metadata}]).encode())
    for filename in ("parser.py", "decode.py"):
        assert (BASE / "backend" / filename).read_bytes() == (
            RUNTIME / filename
        ).read_bytes()


@pytest.mark.parametrize(
    ("width", "ink", "scale"),
    [(560, 22, 3), (980, 177, 3), (980, 20, 2), (1200, 40, 1)],
)
def test_preparation_keeps_original_evidence(width: int, ink: int, scale: int) -> None:
    from backend.decode import ocr_image

    page = Image.new("L", (width, 900), 245)
    ImageDraw.Draw(page).rectangle((50, 55, 350, 140), fill=ink)
    original = page.tobytes()
    copy = ocr_image(page)
    assert copy.size == (width * scale, 900 * scale)
    assert page.tobytes() == original
    foreground = copy.getpixel((75 * scale, 70 * scale))
    background = copy.getpixel((0, 0))
    assert isinstance(foreground, int) and isinstance(background, int)
    assert foreground < background


@pytest.mark.parametrize("angle", [-3.5, 0.0, 3.0])
def test_deskew_and_map_evidence_to_source(angle: float) -> None:
    from backend.decode import correction_angle, source_box

    page = Image.new("L", (500, 600), 255)
    draw = ImageDraw.Draw(page)
    for y in range(35, 550, 35):
        draw.rectangle((22, y, 465, y + 6), fill=0)
    source = page.rotate(angle, fillcolor=255)
    rotation = correction_angle(source)
    assert rotation == pytest.approx(-angle, abs=0.5)
    # A top-left ink patch must map back to the same position after expansion.
    patch = Image.new("L", source.size, 0)
    ImageDraw.Draw(patch).rectangle((30, 42, 54, 56), fill=255)
    rotated = patch.rotate(rotation, expand=True)
    coords = rotated.getbbox()
    assert coords
    x0, y0, x1, y1 = source_box(coords, source.size, rotated.size, rotation)
    assert (x0 + x1) / 2 == pytest.approx(42.5 / 500, abs=0.002)
    assert (y0 + y1) / 2 == pytest.approx(49.5 / 600, abs=0.002)


@pytest.mark.integration
def test_tilted_ocr_does_not_turn_one_into_four() -> None:
    from backend.ingest import unpack
    from backend.isolation import run
    from backend.validation import check
    from tests.unseen_100 import generate

    raw, truth = generate(65, fresh=1)
    fields, _ = unpack(run(raw))
    assert fields["line.3.price"]["raw"] == truth["line.3.price"][0]
    assert check(fields)["status"] == "Needs review"

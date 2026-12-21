"""Reproducible local OCR evaluation. No user files or external traffic."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend.ingest import unpack
from backend.isolation import run, verify
from backend.validation import check
from tests.test_layouts import CASES


def raster(lines: list[str], variant: str) -> bytes:
    font = ImageFont.truetype("arial.ttf", 32)
    canvas = Image.new(
        "L",
        (int(max(font.getlength(line) for line in lines)) + 140, len(lines) * 64 + 112),
        255,
    )
    ImageDraw.Draw(canvas).multiline_text(
        (62, 50), "\n".join(lines), fill=0, font=font, spacing=26
    )
    output = BytesIO()
    if variant == "skew":
        canvas = canvas.rotate(
            2.0, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255
        )
        canvas = canvas.resize((canvas.width // 2, canvas.height // 2))
        canvas.save(output, "JPEG", quality=45)
    elif variant == "jpeg":
        canvas = canvas.resize((canvas.width * 2 // 3, canvas.height * 2 // 3)).filter(
            ImageFilter.GaussianBlur(0.5)
        )
        canvas.save(output, "JPEG", quality=55)
    else:
        canvas.save(output, "PNG")
    return output.getvalue()


def main() -> None:
    assert verify()
    for variant in ["png", "jpeg", "skew"]:
        stats = {"exact": 0, "missing": 0, "different": 0}
        for i, (lines, expected) in enumerate(CASES, 1):
            fields, _ = unpack(run(raster(lines, variant)))
            assert check(fields)["status"] != "Validated"
            errors = []
            for key, value in expected.items():
                actual = fields.get(key, {}).get("raw")
                status = (
                    "exact"
                    if actual == value
                    else "missing"
                    if actual is None
                    else "different"
                )
                stats[status] += 1
                if status != "exact":
                    errors.append((key, actual))
            print(variant, i, errors, flush=True)
        print(variant, stats, flush=True)


if __name__ == "__main__":
    main()

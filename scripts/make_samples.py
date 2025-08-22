from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def make_image(path: Path, size=(1920, 1080), color=(30, 144, 255), text: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    if text:
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 64)
        except Exception:
            font = ImageFont.load_default()
        tw, th = draw.textlength(text, font=font), 64
        x = (size[0] - tw) // 2
        y = (size[1] - th) // 2
        draw.text((x, y), text, fill=(255, 255, 255), font=font)
    img.save(path)


def main() -> None:
    base = Path("assets")
    make_image(base / "img1.png", color=(30, 144, 255), text="Slide 1")
    make_image(base / "img2.png", color=(50, 205, 50), text="Slide 2")


if __name__ == "__main__":
    main()



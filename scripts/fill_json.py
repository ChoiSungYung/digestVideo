from __future__ import annotations

import json
from pathlib import Path


def fill(json_in: str, json_out: str) -> None:
    with open(json_in, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 두 슬라이드만 예시로 채움
    slides = data.get("slides", [])
    if len(slides) >= 1:
        slides[0]["bg"] = "assets/img1.png"
    if len(slides) >= 2:
        slides[1]["bg"] = "assets/img2.png"

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> None:
    fill("out.json", "out.filled.json")


if __name__ == "__main__":
    main()



from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from typing import Any, Dict, List

from .templates import TEMPLATES


# Slide separators: a line that starts with ### or ---
SLIDE_SEP = re.compile(r"^(?:###|---)\s*", re.M)

# Key lines: 제목:, 본문:, 길이:, 전환:
KEY_LINE = re.compile(r"^(제목|본문|길이|전환)\s*:\s*(.*)$")


def _parse_transition(value: str) -> Dict[str, Any]:
    value = value.strip()
    if not value:
        return {"type": "cut", "duration": 0.0}
    parts = value.split()
    if len(parts) == 1:
        transition_type = parts[0]
        return {"type": transition_type, "duration": 0.5 if transition_type == "fade" else 0.0}
    transition_type, duration_str = parts[0], parts[1]
    try:
        duration = float(duration_str)
    except ValueError:
        duration = 0.5 if transition_type == "fade" else 0.0
    return {"type": transition_type, "duration": duration}


def _clean_body(lines: List[str]) -> str:
    text = "\n".join(lines).rstrip()
    return textwrap.dedent(text)


def parse_script_to_json(
    script: str, template_id: str = "company_v1", default_duration: float = 5.0
) -> Dict[str, Any]:
    blocks = [b.strip() for b in SLIDE_SEP.split(script) if b.strip()]
    slides: List[Dict[str, Any]] = []

    for i, block in enumerate(blocks, start=1):
        title: str = ""
        body_lines: List[str] = []
        duration: float = default_duration
        transition: Dict[str, Any] = {"type": "cut", "duration": 0.0}

        lines = block.splitlines()
        mode: str | None = None
        for line in lines:
            match = KEY_LINE.match(line)
            if match:
                key, value = match.group(1), match.group(2)
                if key == "제목":
                    title = value.strip()
                    mode = None
                elif key == "본문":
                    mode = "body"
                    if value.strip():
                        body_lines.append(value)
                elif key == "길이":
                    try:
                        duration = float(value.strip())
                    except Exception:
                        duration = default_duration
                    mode = None
                elif key == "전환":
                    # Apply Korean alias -> English mapping
                    aliases = TEMPLATES[template_id].get("transition_alias", {})
                    raw = value.strip()
                    for ko, en in aliases.items():
                        raw = raw.replace(ko, en)
                    transition = _parse_transition(raw)
                    mode = None
            else:
                if mode == "body":
                    body_lines.append(line)

        slides.append(
            {
                "idx": i,
                "duration": duration,
                "transition": transition,
                "bg": f"{{SLIDE{i}_IMAGE}}",
                "voice": f"{{SLIDE{i}_VOICE}}",
                "text": {"title": title, "body": _clean_body(body_lines)},
                "bind": {slot: None for slot in TEMPLATES[template_id]["overlay_slots"].keys()},
            }
        )

    project = {
        "width": TEMPLATES[template_id]["canvas"]["width"],
        "height": TEMPLATES[template_id]["canvas"]["height"],
        "fps": TEMPLATES[template_id]["canvas"]["fps"],
    }

    output = {
        "version": "1.0",
        "template_id": template_id,
        "project": project,
        "defaults": {"duration": default_duration, "transition": {"type": "cut", "duration": 0.0}},
        "slides": slides,
    }
    return output


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="대본을 템플릿 반영 JSON으로 변환")
    parser.add_argument("--in", dest="input_path", required=True, help="입력 대본 파일 경로")
    parser.add_argument("--out", dest="output_path", required=True, help="출력 JSON 파일 경로")
    parser.add_argument("--template", dest="template_id", default="company_v1", help="템플릿 ID")
    parser.add_argument(
        "--default-duration", dest="default_duration", type=float, default=5.0, help="미기재 시 기본 슬라이드 길이(초)"
    )
    return parser


def main(argv: List[str] | None = None) -> int:
    argp = _build_arg_parser()
    args = argp.parse_args(argv)

    try:
        with open(args.input_path, "r", encoding="utf-8") as f:
            script_text = f.read()
    except FileNotFoundError:
        print(f"입력 파일을 찾을 수 없습니다: {args.input_path}", file=sys.stderr)
        return 1

    data = parse_script_to_json(
        script_text, template_id=args.template_id, default_duration=args.default_duration
    )
    with open(args.output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"JSON 생성 완료: {args.output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



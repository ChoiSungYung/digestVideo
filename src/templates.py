"""Template registry for company video styles and layout.

Expose a single TEMPLATES mapping so both the parser and renderer
can reference identical coordinates, fonts, and canvas settings.
"""

from __future__ import annotations

TEMPLATES = {
    "company_v1": {
        "canvas": {"width": 1920, "height": 1080, "fps": 30, "bg_color": "black"},
        # 텍스트 뒤 배경(반투명 박스)
        "text_bg": {
            "enabled": True,
            "color": (0, 0, 0),
            "opacity": 0.55,
            "pad": {"x": 28, "y": 16},
        },
        "fonts": {
            # 제목 비활성화: title 키 제거하거나 None으로 둘 수 있음
            "body": {
                "size": 42,
                "color": "white",
                "align": "center",
                "font": r"fonts/NotoSansKR-Bold.ttf",
            },
        },
        "layout": {
            # 하단 배치: bottom_margin 기준(클립 높이 고려)
            "body": {"bottom_margin": 140, "line_spacing": 0, "wrap_width": 36},
        },
        "features": {"title": False},
        "overlay_slots": {},
        "transition_alias": {"컷": "cut", "페이드": "fade"},
    }
}



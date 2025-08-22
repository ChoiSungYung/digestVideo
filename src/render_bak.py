from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import os as _os
import platform as _platform
import numpy as _np
from PIL import Image as _PILImage, ImageDraw as _PILDraw, ImageFont as _PILFont

from moviepy.editor import (
    ColorClip,
    CompositeVideoClip,
    ImageClip,
    VideoFileClip,
    concatenate_videoclips,
    TextClip,
)
from proglog import TqdmProgressBarLogger as _TqdmLogger

from .templates import TEMPLATES
from .torch_utils import is_torch_available, is_cuda_available, get_torch_device, is_torchvision_available


def _is_placeholder(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith("{") and value.endswith("}")


def _open_background(path: str | None, width: int, height: int, duration: float):
    if not path or _is_placeholder(path):
        return ColorClip(size=(width, height), color=(0, 0, 0)).set_duration(duration)

    low = path.lower()
    if low.endswith((".mp4", ".mov", ".mkv", ".avi")):
        clip = VideoFileClip(path)
        sub = clip.subclip(0, min(duration, clip.duration))
        return sub.resize((width, height))
    else:
        return ImageClip(path).set_duration(duration).resize((width, height))


def _draw_text_bg(base_clip: Any, text_clip: Any, color=(0, 0, 0), opacity: float = 0.5, pad_x: int = 24, pad_y: int = 12):
    # 텍스트 마스크를 이용해 실제 그려진 영역을 측정, 그 크기에 딱 맞는 박스를 생성
    from moviepy.editor import ColorClip as _CC
    import numpy as _np

    try:
        mask = text_clip.mask.get_frame(0)
        # mask: HxW float in [0,1]; 추출된 유효 픽셀의 좌우/상하 범위를 계산
        rows = _np.where(mask.max(axis=1) > 1e-3)[0]
        cols = _np.where(mask.max(axis=0) > 1e-3)[0]
        if rows.size and cols.size:
            content_h = int(rows[-1] - rows[0] + 1)
            content_w = int(cols[-1] - cols[0] + 1)
            top_offset = int(rows[0])
            left_offset = int(cols[0])
        else:
            raise ValueError("empty mask")
    except Exception:
        # 폴백: 클립 크기 기반
        content_w = int(getattr(text_clip, "w", 0))
        content_h = int(getattr(text_clip, "h", 0))
        left_offset = 0
        top_offset = 0

    w = int(content_w + pad_x * 2)
    h = int(content_h + pad_y * 2)
    bg = _CC(size=(w, h), color=color).set_opacity(opacity).set_duration(text_clip.duration)

    def _pos(t):
        # 텍스트의 현재 위치를 참조해서 박스를 정렬
        tx, ty = text_clip.pos(t)
        if isinstance(tx, str):
            tx_val = (base_clip.w - w) // 2
        else:
            # 텍스트의 내부 오프셋을 감안해 살짝 좌상단으로 이동
            tx_val = int(tx) + left_offset - pad_x
        if isinstance(ty, str):
            ty_val = (base_clip.h - h) // 2
        else:
            ty_val = int(ty) + top_offset - pad_y
        return (tx_val, ty_val)

    return bg.set_position(_pos)


def render_from_json(
    json_path: str,
    template_id: str = "company_v1",
    out_path: str = "output.mp4",
    use_torch: bool = False,
    use_torchvision: bool = False,
    encoder: str = "libx264",
    hw_only: bool = False,
    fps_override: Optional[int] = None,
    scale: Optional[float] = None,
    text_engine: str = "pil",
    preset: Optional[str] = None,
    cq: Optional[int] = None,
    bitrate: Optional[str] = None,
    threads: Optional[int] = None,
    concat_method: str = "chain",
    xfade: Optional[float] = None,
    xfade_type: str = "fade",
    preview_dir: Optional[str] = None,
    show_slots: bool = False,
    logger: Optional[Any] = None,
    no_audio: bool = False,
) -> None:
    with open(json_path, "r", encoding="utf-8") as f:
        cfg: Dict[str, Any] = json.load(f)

    template = TEMPLATES[template_id]
    width = template["canvas"]["width"]
    height = template["canvas"]["height"]
    fps = template["canvas"]["fps"]
    if isinstance(fps_override, int) and fps_override > 0:
        fps = int(fps_override)

    out_scale = 1.0
    if isinstance(scale, float) and scale > 0:
        out_scale = float(scale)
    features = template.get("features", {})

    composed_clips: List[Any] = []
    # 내부: PIL 텍스트 렌더러
    def _render_text_pil_to_clip(text: str, font_cfg: Dict[str, Any], max_width_px: Optional[int]) -> Any:
        # 글꼴 로드
        font_path = font_cfg.get("font")
        font_size = int(font_cfg.get("size", 40))
        try:
            font = _PILFont.truetype(font_path, font_size) if font_path else _PILFont.load_default()
        except Exception:
            font = _PILFont.load_default()

        # 줄바꿈 단위로 분해 후 폭 기준으로 재래핑
        align = font_cfg.get("align", "center")
        lines: List[str] = []
        for para in str(text).split("\n"):
            words = para.split(" ")
            cur: List[str] = []
            for w in words:
                test = (" ".join(cur + [w])).strip()
                if not test:
                    cur.append(w)
                    continue
                if max_width_px is None:
                    cur = [test]
                    continue
                # 폭 측정
                bbox = _PILDraw.Draw(_PILImage.new("L", (1, 1))).textbbox((0, 0), test, font=font)
                if bbox and (bbox[2] - bbox[0]) <= max_width_px:
                    cur.append(w)
                else:
                    if cur:
                        lines.append(" ".join(cur))
                    cur = [w]
            if cur:
                lines.append(" ".join(cur))
            if not words:
                lines.append("")

        # 각 줄 너비/전체 높이 계산
        draw_dummy = _PILDraw.Draw(_PILImage.new("L", (1, 1)))
        widths: List[int] = []
        heights: List[int] = []
        line_spacing = int(font_size * 0.25)
        for line in lines:
            bbox = draw_dummy.textbbox((0, 0), line if line else " ", font=font)
            w = max(1, (bbox[2] - bbox[0]))
            h = max(1, (bbox[3] - bbox[1]))
            widths.append(w)
            heights.append(h)
        img_w = max(widths or [1])
        if max_width_px is not None:
            img_w = min(img_w, max_width_px)
        text_h = sum(heights) + line_spacing * (len(lines) - 1 if lines else 0)

        # 투명 배경 RGBA 캔버스
        img = _PILImage.new("RGBA", (max(1, img_w), max(1, text_h)), (0, 0, 0, 0))
        draw = _PILDraw.Draw(img)
        y = 0
        fill = font_cfg.get("color", "white")
        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line if line else " ", font=font)
            lw = max(1, (bbox[2] - bbox[0]))
            lh = max(1, (bbox[3] - bbox[1]))
            if align == "left":
                x = 0
            elif align == "right":
                x = img_w - lw
            else:
                x = (img_w - lw) // 2
            draw.text((x, y), line, font=font, fill=fill)
            y += lh + line_spacing

        arr = _np.array(img)
        return ImageClip(arr)

    for slide in cfg["slides"]:
        duration: float = float(slide.get("duration", 5))
        base = _open_background(slide.get("bg"), width, height, duration)
        layers = [base]

        # Title
        title_text = slide.get("text", {}).get("title")
        title_cfg = template.get("fonts", {}).get("title")
        title_layout = template.get("layout", {}).get("title")
        if (
            title_text
            and title_cfg is not None
            and title_layout is not None
            and features.get("title", True)
        ):
            if text_engine == "pil":
                # 제목은 폭 제한이 없으면 캔버스 90%로 제한
                maxw = int(width * 0.9)
                title_clip = _render_text_pil_to_clip(title_text, title_cfg, maxw)
            else:
                title_clip = TextClip(
                    title_text,
                    fontsize=int(title_cfg["size"]),
                    color=title_cfg["color"],
                    method="caption",
                    align=title_cfg.get("align", "center"),
                    font=title_cfg.get("font"),
                )
            if isinstance(title_layout, dict) and "bottom_margin" in title_layout:
                margin = int(title_layout["bottom_margin"])
                pos_fn = (lambda t, c=title_clip: ("center", height - margin - c.h))
                clip = title_clip.set_duration(duration).set_position(pos_fn)
                # optional bg
                tbg = template.get("text_bg", {})
                if tbg.get("enabled"):
                    layers.append(_draw_text_bg(base, clip, tbg.get("color", (0, 0, 0)), float(tbg.get("opacity", 0.5)), int(tbg.get("pad", {}).get("x", 24)), int(tbg.get("pad", {}).get("y", 12))))
                layers.append(clip)
            else:
                pos_val = title_layout.get("pos", ("center", "center")) if isinstance(title_layout, dict) else ("center", "center")
                clip = title_clip.set_duration(duration).set_position(pos_val)
                tbg = template.get("text_bg", {})
                if tbg.get("enabled"):
                    layers.append(_draw_text_bg(base, clip, tbg.get("color", (0, 0, 0)), float(tbg.get("opacity", 0.5)), int(tbg.get("pad", {}).get("x", 24)), int(tbg.get("pad", {}).get("y", 12))))
                layers.append(clip)

        # Body
        body_text = slide.get("text", {}).get("body")
        if body_text:
            body_cfg = template["fonts"]["body"]
            # width constraint for wrapping (80% of canvas)
            text_override = slide.get("text_override", {}).get("body", {})
            if text_override:
                w_override = int(text_override.get("w", int(width * 0.8)))
                x_override = int(text_override.get("x", (width - w_override) // 2))
                y_override = int(text_override.get("y", int(height * 0.8)))

                if text_engine == "pil":
                    body_clip = _render_text_pil_to_clip(body_text, body_cfg, w_override)
                else:
                    body_clip = TextClip(
                        body_text,
                        fontsize=int(body_cfg["size"]),
                        color=body_cfg["color"],
                        method="caption",
                        align=body_cfg.get("align", "center"),
                        size=(w_override, None),
                        font=body_cfg.get("font"),
                    )
                clip = body_clip.set_duration(duration).set_position((x_override, y_override))
                tbg = template.get("text_bg", {})
                if tbg.get("enabled"):
                    layers.append(_draw_text_bg(base, clip, tbg.get("color", (0, 0, 0)), float(tbg.get("opacity", 0.5)), int(tbg.get("pad", {}).get("x", 24)), int(tbg.get("pad", {}).get("y", 12))))
                layers.append(clip)
            else:
                if text_engine == "pil":
                    body_clip = _render_text_pil_to_clip(body_text, body_cfg, int(width * 0.8))
                else:
                    body_clip = TextClip(
                        body_text,
                        fontsize=int(body_cfg["size"]),
                        color=body_cfg["color"],
                        method="caption",
                        align=body_cfg.get("align", "center"),
                        size=(int(width * 0.8), None),
                        font=body_cfg.get("font"),
                    )
                body_layout = template["layout"].get("body", {})
                if "bottom_margin" in body_layout:
                    margin = int(body_layout["bottom_margin"])
                    pos_fn = (lambda t, c=body_clip: ("center", height - margin - c.h))
                    clip = body_clip.set_duration(duration).set_position(pos_fn)
                    tbg = template.get("text_bg", {})
                    if tbg.get("enabled"):
                        layers.append(_draw_text_bg(base, clip, tbg.get("color", (0, 0, 0)), float(tbg.get("opacity", 0.5)), int(tbg.get("pad", {}).get("x", 24)), int(tbg.get("pad", {}).get("y", 12))))
                    layers.append(clip)
                else:
                    pos_val = body_layout.get("pos", ("center", "center"))
                    clip = body_clip.set_duration(duration).set_position(pos_val)
                    tbg = template.get("text_bg", {})
                    if tbg.get("enabled"):
                        layers.append(_draw_text_bg(base, clip, tbg.get("color", (0, 0, 0)), float(tbg.get("opacity", 0.5)), int(tbg.get("pad", {}).get("x", 24)), int(tbg.get("pad", {}).get("y", 12))))
                    layers.append(clip)

        # Overlay slots
        for name, slot in template.get("overlay_slots", {}).items():
            path = slide.get("bind", {}).get(name)
            if not path:
                # 가이드만 표시 (요청 시)
                if show_slots:
                    from moviepy.editor import ColorClip as _CC
                    guide = (
                        _CC(size=(slot["w"], slot["h"]), color=(0, 255, 0))
                        .set_opacity(0.15)
                        .set_duration(duration)
                        .set_position((slot["x"], slot["y"]))
                    )
                    layers.append(guide)
                continue
            low = str(path).lower()
            if low.endswith((".mp4", ".mov", ".mkv", ".avi")):
                ov = VideoFileClip(path)
                ov = ov.subclip(0, min(duration, ov.duration))
            else:
                ov = ImageClip(path).set_duration(duration)
            # 이미지/영상 위치를 쉽게 조정할 수 있도록 슬라이드별 오버라이드 지원
            slide_override = slide.get("override", {}).get(name, {})
            w = int(slide_override.get("w", slot["w"]))
            h = int(slide_override.get("h", slot["h"]))
            x = int(slide_override.get("x", slot["x"]))
            y = int(slide_override.get("y", slot["y"]))

            ov = ov.resize((w, h))
            ov = ov.set_position((x, y))
            # 가이드 박스(디버그): override에 debug:true 면 테두리 표시용 박스 추가 가능(간단히 반투명)
            if slide_override.get("debug"):
                from moviepy.editor import ColorClip as _CC
                guide = _CC(size=(w, h), color=(0, 255, 0)).set_opacity(0.15).set_duration(duration).set_position((x, y))
                layers.append(guide)
            layers.append(ov)

        composed = CompositeVideoClip(layers).set_duration(duration)

        # Torch/Torchvision 가용 시 간단한 프레임 필터 적용 옵션 (no-op GPU 왕복)
        if use_torchvision and is_torch_available() and is_torchvision_available():
            device = get_torch_device(prefer_cuda=True)

            def _tv_fx(frame):  # frame: HxWx3 uint8
                try:
                    import torch
                    import torchvision.transforms as _T

                    img = torch.from_numpy(frame).permute(2, 0, 1).to(device)  # C,H,W
                    img = img.to(torch.float32) / 255.0
                    # 간단한 no-op 파이프라인 (확장 시 여기 연결)
                    # ex) img = _T.functional.adjust_brightness(img, 1.0)
                    out = (img.clamp(0.0, 1.0) * 255.0).to(torch.uint8).permute(1, 2, 0)
                    return out.cpu().numpy()
                except Exception:
                    return frame

            composed = composed.fl_image(_tv_fx)
        elif use_torch and is_torch_available():
            device = get_torch_device(prefer_cuda=True)

            def _fx(frame):  # frame: HxWx3 uint8
                try:
                    import torch

                    t = torch.from_numpy(frame).to(device)
                    t = t.float()
                    t = torch.clamp(t * 1.0, 0, 255)
                    return t.byte().cpu().numpy()
                except Exception:
                    return frame

            composed = composed.fl_image(_fx)

        composed_clips.append(composed)

        # 미리보기 이미지 저장(옵션)
        if preview_dir:
            outdir = Path(preview_dir)
            outdir.mkdir(parents=True, exist_ok=True)
            snap_t = max(0.0, min(duration / 2.0, max(0.0, duration - 0.01)))
            composed.save_frame(str(outdir / f"preview_{len(composed_clips):02d}.png"), t=snap_t)

    # Apply default crossfade between clips if requested or inferable
    inferred_xfade: float = 0.0
    if xfade is not None:
        inferred_xfade = max(0.0, float(xfade))
    else:
        # infer from JSON slides if they define fade transitions; pick a conservative value
        fades: List[float] = []
        for s in cfg.get("slides", []):
            tr = s.get("transition", {})
            if isinstance(tr, dict) and tr.get("type") == "fade":
                try:
                    d = float(tr.get("duration", 0.0))
                except Exception:
                    d = 0.0
                if d > 0:
                    fades.append(d)
        if fades:
            inferred_xfade = max(0.0, min(fades))
        else:
            inferred_xfade = 0.5 if xfade_type == "fade" else 0.0

    # 강제 체인 연결 시에는 크로스페이드 비활성화(사용자가 --xfade 명시한 경우만 허용)
    if concat_method == "chain":
        inferred_xfade = max(0.0, float(xfade)) if xfade is not None else 0.0

    if inferred_xfade > 0 and len(composed_clips) >= 2 and xfade_type == "fade" and concat_method != "chain":
        # crossfade-in on every clip after the first, and overlap by padding
        for i in range(1, len(composed_clips)):
            composed_clips[i] = composed_clips[i].crossfadein(inferred_xfade)
        final = concatenate_videoclips(composed_clips, method="compose", padding=-inferred_xfade)
    else:
        final = concatenate_videoclips(composed_clips, method=concat_method)

    # 출력 해상도 스케일(최종 단계에서 일괄 적용)
    if out_scale != 1.0:
        final = final.resize(out_scale)

    ffmpeg_params: List[str] = []
    if preset:
        ffmpeg_params += ["-preset", preset]

    # 스레드 자동 설정: 미지정 시 CPU 코어-1 사용(최소 1)
    if threads is None:
        cpu_count = _os.cpu_count() or 1
        threads = max(1, cpu_count - 1)

    # 색공간/픽셀포맷 강제 설정: HD 이상은 BT.709, 그 이하는 BT.601, TV range
    _cs = "bt709" if max(width, height) >= 720 else "bt601"
    def _ensure_param(flag: str, value: str):
        try:
            idx = ffmpeg_params.index(flag)
            # 이미 있으면 덮어쓰지 않음
            return
        except ValueError:
            ffmpeg_params.extend([flag, value])

    _ensure_param("-pix_fmt", "yuv420p")
    _ensure_param("-colorspace", _cs)
    _ensure_param("-color_primaries", _cs)
    _ensure_param("-color_trc", _cs)
    _ensure_param("-color_range", "tv")

    def _write(codec_choice: str):
        return final.write_videofile(
            out_path,
            fps=fps,
            codec=codec_choice,
            audio=(not no_audio),
            audio_codec=(None if no_audio else "aac"),
            threads=threads,
            bitrate=(None if (cq is not None and "nvenc" in codec_choice) else bitrate),
            ffmpeg_params=ffmpeg_params,
            logger=logger,
        )

    # 기본 진행률 로거(미지정 시 tqdm 기반으로 표시)
    if logger is None:
        logger = _TqdmLogger()

    # 하드웨어 인코더 자동 선택 (요청 시)
    if hw_only:
        # NVENC 우선, 그 다음 QSV, 마지막으로 AMF (Windows 가정)
        if is_cuda_available():
            encoder = "h264_nvenc"
            if preset is None:
                preset = "p1"
        else:
            if _platform.system().lower() == "windows":
                # 장치 감지 없이 보수적으로 QSV -> AMF 순
                encoder = "h264_qsv"
                if preset is None:
                    preset = "medium"
            else:
                # 기타 OS에선 소프트웨어 우회 방지 위해 NVENC 미사용 시 에러 유도
                encoder = "h264_nvenc"
                if preset is None:
                    preset = "p1"

    # preset 반영 (위에서 정했을 수 있음)
    if preset and "-preset" not in ffmpeg_params:
        # moviepy의 preset 인자도 존재하지만, ffmpeg_params로 강제 전달
        if "-preset" not in ffmpeg_params:
            ffmpeg_params += ["-preset", str(preset)]

    # NVENC 상수 QP 모드 지원 (품질 대신 속도/단순화)
    if cq is not None and ("nvenc" in encoder):
        try:
            _ = int(cq)
            ffmpeg_params += ["-rc", "constqp", "-cq", str(int(cq))]
        except Exception:
            pass

    # 하드웨어 전용 요청 시 소프트웨어 폴백 금지
    if hw_only:
        _write(encoder)
    else:
        try:
            _write(encoder)
        except Exception:
            if encoder != "libx264":
                _write("libx264")
            else:
                raise


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="JSON 기반 템플릿 렌더")
    parser.add_argument("--json", dest="json_path", required=True, help="입력 JSON 경로")
    parser.add_argument("--out", dest="out_path", default="output.mp4", help="출력 비디오 경로")
    parser.add_argument("--template", dest="template_id", default="company_v1", help="템플릿 ID")
    parser.add_argument("--torch", dest="use_torch", action="store_true", help="PyTorch 프레임 필터 사용")
    parser.add_argument("--torchvision", dest="use_torchvision", action="store_true", help="torchvision 프레임 파이프라인 사용")
    parser.add_argument("--encoder", dest="encoder", default="libx264", help="ffmpeg 인코더 (예: libx264, h264_nvenc)")
    parser.add_argument("--hw-only", dest="hw_only", action="store_true", help="가능한 경우 하드웨어 인코더만 사용 (소프트웨어 폴백 금지)")
    parser.add_argument("--text-engine", dest="text_engine", choices=["moviepy", "pil"], default="pil", help="텍스트 렌더링 엔진 선택")
    parser.add_argument("--cq", dest="cq", type=int, default=None, help="NVENC 상수 QP 값 (예: 26). 설정 시 bitrate 무시")
    parser.add_argument("--fps", dest="fps_override", type=int, default=None, help="출력 FPS 오버라이드")
    parser.add_argument("--scale", dest="scale", type=float, default=None, help="최종 출력 해상도 스케일 (예: 0.5)")
    parser.add_argument("--preset", dest="preset", default=None, help="ffmpeg preset (libx264: veryfast,fast,medium... / nvenc: p1~p7)")
    parser.add_argument("--bitrate", dest="bitrate", default=None, help="비디오 비트레이트 (예: 8M)")
    parser.add_argument("--threads", dest="threads", type=int, default=None, help="ffmpeg 스레드 수")
    parser.add_argument("--no-audio", dest="no_audio", action="store_true", help="오디오 완전 비활성화")
    parser.add_argument("--concat", dest="concat_method", default="chain", help="클립 연결 방법: chain|compose")
    parser.add_argument("--xfade", dest="xfade", type=float, default=None, help="기본 크로스페이드 지속(초). 미지정 시 JSON 또는 0.5s")
    parser.add_argument("--xfade-type", dest="xfade_type", default="fade", help="크로스페이드 타입: fade")
    parser.add_argument("--preview-dir", dest="preview_dir", default=None, help="렌더 전 슬라이드별 PNG 미리보기 저장 폴더")
    parser.add_argument("--show-slots", dest="show_slots", action="store_true", help="에셋이 없어도 슬롯 가이드 박스 표시")
    return parser


def main(argv: List[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    render_from_json(
        args.json_path,
        template_id=args.template_id,
        out_path=args.out_path,
        use_torch=args.use_torch,
        use_torchvision=args.use_torchvision,
        encoder=args.encoder,
        hw_only=args.hw_only,
        text_engine=args.text_engine,
        cq=args.cq,
        fps_override=args.fps_override,
        scale=args.scale,
        preset=args.preset,
        bitrate=args.bitrate,
        threads=args.threads,
        concat_method=args.concat_method,
        xfade=args.xfade,
        xfade_type=args.xfade_type,
        preview_dir=args.preview_dir,
        show_slots=args.show_slots,
        no_audio=args.no_audio,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




# digestMovie: 대본 → 템플릿 반영 JSON 생성기 (MoviePy 렌더 포함)

회사 템플릿(`company_v1`)을 기준으로 대본을 붙여넣으면, MoviePy에 바로 투입 가능한 JSON을 생성합니다. 이미지/나레이션은 자리표시자(placeholder)로 두고, 사후에 파일 경로만 매핑해 렌더합니다.

## 구성
- `src/templates.py`: 템플릿 레지스트리(`TEMPLATES`)
- `src/parser.py`: 대본 → JSON 변환기(CLI 포함)
- `src/render.py`: JSON → 영상 렌더(스켈레톤, CLI 포함)
- `sample_script.txt`: 입력 대본 예시
- `requirements.txt`: 의존성

## 대본 포맷
슬라이드 구분은 `###` 또는 `---` 라인으로 합니다. 키는 다음만 사용합니다:
- `제목:`
- `본문:` (다음 키/구분자 전까지 여러 줄 허용)
- `길이:` (초 단위, 예: `6` 또는 `6.5`)
- `전환:` (예: `fade 0.5` / 미기재 시 기본값 cut 0.0)

예시: `sample_script.txt` 참고

## Windows 설치/실행 가이드
1) Python 설치 (미설치 시)
- Microsoft Store가 아닌 정식 설치본 권장: `https://www.python.org/downloads/`
- 설치 시 "Add Python to PATH" 체크

2) 가상환경 및 의존성 설치 (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

3) 대본 → JSON 변환
```powershell
python -m src.parser --in sample_script.txt --out out.json --template company_v1 --default-duration 5
```

4) JSON → 영상 렌더 (선택)
```powershell
python -m src.render --json out.json --out output.mp4 --template company_v1 [--torch]
```

- 자리표시자 그대로면 검은 배경 + 텍스트만 출력됩니다.
- `out.json`의 `slides[i].bg`, `slides[i].voice`, `slides[i].bind.BROLL1` 등에 실제 파일 경로를 채우면 오버레이/배경/오디오가 반영됩니다.
 - `--torch`를 주면 PyTorch가 설치되어 있고 CUDA 사용 가능 시 GPU 경유 프레임 필터가 적용됩니다.

## 주의사항
- TextClip은 Windows에서 ImageMagick이 필요할 수 있습니다.
  - 설치: `https://imagemagick.org/script/download.php` (설치 중 "Install legacy utilities (convert)" 체크)
  - 문제가 있으면 `TextClip`의 `method`를 조정하거나 폰트 경로를 명시하십시오.
- FFmpeg은 `imageio-ffmpeg`가 자동 제공하지만, 환경에 따라 시스템 FFmpeg이 필요할 수 있습니다.

## 템플릿 커스터마이즈
`src/templates.py`의 `TEMPLATES["company_v1"]`에서 다음을 조정하세요:
- `canvas`: 크기/프레임레이트/배경색
- `fonts`: 제목/본문 폰트 크기·색·정렬
- `layout`: 제목/본문 위치, 줄 간격, 래핑 폭 등
- `overlay_slots`: 오버레이(BROLL) 슬롯 좌표/크기
- `transition_alias`: 한글 → 영문 전환 별칭

## JSON 스키마(요약)
```json
{
  "version": "1.0",
  "template_id": "company_v1",
  "project": { "width": 1920, "height": 1080, "fps": 30 },
  "defaults": {
    "duration": 5.0,
    "transition": { "type": "cut", "duration": 0.0 }
  },
  "slides": [
    {
      "idx": 1,
      "duration": 5.0,
      "transition": { "type": "fade", "duration": 0.5 },
      "bg": "{SLIDE1_IMAGE}",
      "voice": "{SLIDE1_VOICE}",
      "text": { "title": "…", "body": "…" },
      "bind": { "BROLL1": null, "BROLL2": null }
    }
  ]
}
```

## 빠른 체크리스트
- Python 설치 및 PATH 등록
- 가상환경 생성/활성화
- `pip install -r requirements.txt`
- `python -m src.parser --in sample_script.txt --out out.json`
- (선택) `python -m src.render --json out.json --out output.mp4`



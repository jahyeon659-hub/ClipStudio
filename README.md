# ClipStudio

> **사용하실 분은 여기부터:** [최신 버전 받기](https://github.com/jahyeon659-hub/ClipStudio/releases/latest) →
> `ClipStudio-Setup-<버전>.exe` 를 받아 실행하면 끝입니다(파이썬·터미널 필요 없음).
> 그림으로 된 설치·사용 설명서: 같은 페이지의 `ClipStudio-Guide.html` (받아서 두 번 누르면 열림) 또는 저장소의 [docs/ClipStudio-Guide.html](docs/ClipStudio-Guide.html)

## 개발용 안내

라이브 풀영상에서 완성본을 만드는 Windows 프로그램. 영상 처리는 각 PC에서 FFmpeg로 하며, 영상 업로드는 없음.

| 기능 | 완성본 구성 |
|---|---|
| **클립 만들기** | 원본 + 타임스탬프(+ 하이라이트 10초 내외) → **하이라이트 → 본 영상 → 고른 아웃트로들** (인트로·중간광고 없음) |
| **방송 분할하기** | 원본 + 유튜브 링크 → 자막(타임스탬프+대사) → 1부/2부/3부 자동 분할 → **인트로 → 각 부 → 고른 아웃트로들**, 1부에만 중간광고 선택 (clip-auto 와 같은 규칙) |
| **소재 관리** | 인트로 1개, 중간광고 1개, 아웃트로 여러 개 등록·교체·순서. 등록한 영상이 그대로 쓰이고, 교체하면 다음 작업부터 바뀐 영상 사용 |

## 구조
```
app.py              화면(ui/) ↔ 핵심 기능(core/) 연결 (pywebview)
core/
  jobs.py           작업 검증·실행·진행률·취소 (mode: clip | broadcast, 한 번에 한 작업)
  packager.py       완성본 ffmpeg 명령 (clip-auto/tools/package_clips.py 를 일반화, 하이라이트 구간 포함, 비율 다른 소재는 검은 여백)
  transcript.py     유튜브 자막 받기(yt-dlp, 영상은 받지 않음) / .vtt·.srt 읽기 → [{t, text, turn}]
  segmenter.py      대본에서 '○부 시작하겠습니다'·'○○○ 님이었습니다. 고맙습니다' 로 부 나누기, 게스트 이름 추정
  audio.py          원본 음량으로 말 사이 무음 틈 찾기 → 부 시작·끝을 말소리 경계에 맞춤
  midroll_finder.py 1부 중간광고 후보(앵커 최종 질문 직후·답변 직전의 무음 틈) — 사용자가 고르기 전에는 넣지 않음
  assets_store.py   소재 보관함 (%APPDATA%\ClipStudio\assets, library.json), select(): 작업에 쓸 소재
  settings.py       설정·두 화면의 마지막 작업 (%APPDATA%\ClipStudio\settings.json)
  encoder.py        CPU libx264 veryfast/CRF18 기본, 선택 시 그래픽카드(NVENC/QSV/AMF) — 실패하면 CPU
  ffmpeg_runner.py  콘솔 창 없이 실행, -progress 로 진행률, 취소
  probe.py          영상 정보, 소재 앞뒤 검은 화면·무음 점검
  media_server.py   미리보기용 로컬 파일 서버(127.0.0.1, 구간 요청)
  paths.py          bin/ 의 ffmpeg·ffprobe·yt-dlp 우선, 없으면 PATH
ui/                 index.html, style.css, app.js (두 작업 화면은 app.js 의 wsHTML() 한 틀로 만듦)
```

## 개발 실행
```powershell
python -m pip install -r requirements.txt
python app.py
```
- `CLIPSTUDIO_DATA=<폴더>` : 소재·설정 폴더를 바꿔 시험
- `CLIPSTUDIO_DEBUG=1` : 개발자 도구
- yt-dlp 는 처음 쓸 때 `%APPDATA%\ClipStudio\tools\yt-dlp.exe` 로 복사되고, 자막 받기에 실패하면 스스로 업데이트 후 다시 시도.
- 받은 자막은 `%APPDATA%\ClipStudio\broadcast\<영상 id>\` 에 두고 다시 받지 않음.

## 규칙
- 원본 파일은 읽기만 함. 결과는 `이름.작업중.mp4` → 길이 검증 후 `이름.mp4` (같은 이름이 있으면 `이름 (2).mp4`).
- 하이라이트·본 영상은 프레임 단위로 정확히 자름(여유분 없음).
- 중간광고는 방송 분할하기의 1부(첫 구간)에만, 선택했을 때만. 구간 시작+5초 ~ 끝-5초 안쪽만 허용.
- 소재에 전환 효과/페이드를 넣지 않음, 소재 파일을 자르지 않음.

# ClipStudio (개발용 안내)

라이브 풀영상에서 타임스탬프로 구간을 지정해 **인트로 → 본 영상(→ 중간광고) → 아웃트로** 완성본을 만드는 Windows 프로그램.
영상 처리는 각 PC에서 FFmpeg로 하며, 외부 업로드는 없음.

## 구조
```
app.py              화면(ui/) ↔ 핵심 기능(core/) 연결 (pywebview)
core/
  packager.py       완성본 ffmpeg 명령 (clip-auto/tools/package_clips.py 를 일반화, 비율 다른 소재는 검은 여백)
  jobs.py           작업 검증·실행·진행률·취소 (한 번에 한 작업)
  assets_store.py   소재 보관함 (%APPDATA%\ClipStudio\assets, library.json)
  settings.py       설정 (%APPDATA%\ClipStudio\settings.json)
  encoder.py        CPU libx264 veryfast/CRF18 기본, 선택 시 그래픽카드(NVENC/QSV/AMF) — 실패하면 CPU
  ffmpeg_runner.py  콘솔 창 없이 실행, -progress 로 진행률, 취소
  probe.py          영상 정보, 소재 앞뒤 검은 화면·무음 점검
  media_server.py   미리보기용 로컬 파일 서버(127.0.0.1, 구간 요청)
  paths.py          bin/ffmpeg.exe 우선, 없으면 PATH
ui/                 index.html, style.css, app.js
```

## 개발 실행
```powershell
python -m pip install -r requirements.txt
python app.py
```
- `CLIPSTUDIO_DATA=<폴더>` : 소재·설정 폴더를 바꿔 시험
- `CLIPSTUDIO_DEBUG=1` : 개발자 도구

## 규칙
- 원본 파일은 읽기만 함. 결과는 `이름.작업중.mp4` → 길이 검증 후 `이름.mp4` (같은 이름이 있으면 `이름 (2).mp4`).
- 중간광고는 클립 1에만, 시각을 비우면 넣지 않음. 클립 시작+5초 ~ 끝-5초 안쪽만 허용.
- 소재에 전환 효과/페이드를 넣지 않음, 소재 파일을 자르지 않음.

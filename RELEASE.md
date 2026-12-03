# 새 버전 배포하기 (개발자용)

직원 PC의 ClipStudio는 켤 때 공개 저장소 `jahyeon659-hub/ClipStudio`의 **최신 Release**를 확인합니다.
Release 에 `ClipStudio-Setup-<버전>.exe` 가 있고 버전이 더 높으면 "새 버전" 알림이 뜨고,
직원이 "지금 업데이트"를 누르면 받아서 설치 → 프로그램이 다시 켜집니다(작업 중에는 막힘).

## 순서
1. `core/version.py` 의 `VERSION` 을 올립니다 (예: `0.1.0` → `0.1.1`).
2. 설치 파일 만들기
   ```powershell
   .\build.ps1
   ```
   결과: `%LOCALAPPDATA%\ClipStudio-build\release\ClipStudio-Setup-<버전>.exe`
3. 코드 올리기
   ```powershell
   git add -A; git commit -m "v0.1.1"; git push
   ```
4. Release 만들기 (태그는 `v` + 버전)
   ```powershell
   gh release create v0.1.1 "$env:LOCALAPPDATA\ClipStudio-build\release\ClipStudio-Setup-0.1.1.exe" docs\ClipStudio-Guide.html --title "ClipStudio 0.1.1" --notes "바뀐 점"
   ```
   - 사용 설명서 `docs\ClipStudio-Guide.html` 도 함께 첨부합니다(화면이 바뀌었으면 설명서 그림·버전 표기도 먼저 고치기).
     첨부 파일 이름에 한글을 쓰면 GitHub 가 지우므로 영어 이름을 유지합니다.
   - Draft / Pre-release 로 만들면 직원에게 알림이 가지 않습니다(시험용으로 쓸 수 있음).

## 주의
- `installer/ClipStudio.iss` 의 `AppId` 는 절대 바꾸지 않습니다(바꾸면 업데이트가 아니라 별도 설치가 됨).
- 코드 서명이 없어 **처음 설치할 때** Windows SmartScreen 경고가 뜹니다 → "추가 정보" → "실행".
  프로그램 안의 자동 업데이트는 이 경고 없이 설치됩니다.
- 소재·설정은 `%APPDATA%\ClipStudio` 에 있어 업데이트·재설치·제거 후에도 남습니다.
- 저장소가 공개라 소스 코드도 공개됩니다. 비밀번호·토큰 등을 코드에 넣지 마세요.

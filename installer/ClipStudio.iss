; ClipStudio 설치 파일 (Inno Setup 6). build.ps1 이 /DAppVersion=x.y.z 를 넘겨 컴파일함.
; - 사용자 폴더에 설치(관리자 권한 불필요): %LOCALAPPDATA%\Programs\ClipStudio
; - 소재·설정(%APPDATA%\ClipStudio)은 건드리지 않음 → 업데이트·재설치 후에도 유지, 제거해도 남음
; - 자동 업데이트는 /SILENT 로 실행 → 설치가 끝나면 프로그램이 다시 켜짐

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef DistDir
  #define DistDir "..\dist\ClipStudio"
#endif

[Setup]
; AppId 는 절대 바꾸지 말 것(바꾸면 업데이트가 아니라 별도 프로그램으로 설치됨)
AppId={{1B429EAA-63B0-4999-9197-6096505383D4}
AppName=ClipStudio
AppVersion={#AppVersion}
AppVerName=ClipStudio {#AppVersion}
AppPublisher=ClipStudio
DefaultDirName={autopf}\ClipStudio
DefaultGroupName=ClipStudio
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\release
OutputBaseFilename=ClipStudio-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\ClipStudio.exe
WizardStyle=modern

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 바로가기 만들기"; GroupDescription: "추가 작업:"

[InstallDelete]
; 이전 버전 파일 정리(새 버전에서 빠진 파일이 남지 않게)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ClipStudio"; Filename: "{app}\ClipStudio.exe"
Name: "{group}\ClipStudio 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ClipStudio"; Filename: "{app}\ClipStudio.exe"; Tasks: desktopicon

[Run]
; 직접 설치: 마지막 화면의 "실행" 체크박스 / 자동 업데이트(/SILENT): 설치 후 자동 실행
Filename: "{app}\ClipStudio.exe"; Description: "ClipStudio 실행"; Flags: nowait postinstall

; 한일 판금 전개 설치 프로그램 (Inno Setup 6)
;   iscc /DMyVersion=1.0.0 packaging\setup.iss          전체판
;   iscc /DMyVersion=1.0.0 /DLite packaging\setup.iss    전개 전용판 (따로 설치 — 둘 다 깔 수 있음)
#ifndef MyVersion
  #define MyVersion "1.0.0"
#endif
; 같이 받을 수 있는 오픈소스 프로그램 (설치할 때 인터넷으로 받는다 — 설치 파일 크기는 그대로)
;   FieldCraft (강도 해석, MIT/Apache-2.0) : 빌드할 때 /DFieldCraftVer=0.11.0 처럼 최신 판 번호를 넘긴다
;   Serpentine3D (Rhino · SketchUp 열기, MIT) : 그 설치 프로그램을 조용히 (/VERYSILENT /CURRENTUSER) 돌린다
#ifndef FieldCraftVer
  #define FieldCraftVer "0.11.0"
#endif
#define FieldCraftZip "fieldcraft-" + FieldCraftVer + "-windows-x64.zip"
#define FieldCraftUrl "https://github.com/tangency-labs/fieldcraft/releases/download/v" + FieldCraftVer + "/" + FieldCraftZip
#define SerpUrl "https://github.com/chisomobanzi/Serpentine3D/releases/latest/download/Serpentine3D-Setup-x86_64.exe"
; ODA File Converter (DWG 열기): ODA 사용권이 재배포를 제한하므로 설치 파일에 넣지 않는다. 대신 설치 프로그램과
; 같은 폴더 (회사 공유 폴더) 에 ODAFileConverter-Setup.msi 가 있으면 그것을 조용히 설치하는 항목이 나타난다.
#define OdaMsi "ODAFileConverter-Setup.msi"
#ifdef Lite
  #define AppTitle "한일 판금 전개 (전개 전용)"
  #define AppExe "HanilUnfoldLite"
  #define AppGuid "{{3A9E6D52-8B17-4F0C-A2C4-5E7B91D0F3A8}"
#else
  #define AppTitle "한일 판금 전개"
  #define AppExe "HanilUnfold"
  #define AppGuid "{{6C0B7B0E-2F5B-4C1E-9F64-6A1C1E5A7D21}"
#endif

[Setup]
AppId={#AppGuid}
AppName={#AppTitle}
AppVersion={#MyVersion}
AppVerName={#AppTitle} {#MyVersion}
VersionInfoVersion={#MyVersion}
VersionInfoProductName={#AppTitle}
AppPublisher=한일특장(주)
AppPublisherURL=https://www.hanil-steel.com
AppSupportURL=https://www.hanil-steel.com
AppCopyright=Copyright (C) 2025-2026 한일특장(주)
VersionInfoCompany=한일특장(주)
VersionInfoCopyright=Copyright (C) 2025-2026 한일특장(주)
DefaultDirName={autopf}\{#AppExe}
DefaultGroupName={#AppTitle}
UninstallDisplayIcon={app}\{#AppExe}.exe
OutputDir=..\dist
OutputBaseFilename={#AppExe}-Setup-{#MyVersion}
SetupIconFile=..\hanil_unfold\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 관리자 권한 없이도 설치할 수 있게 (내 계정에만 설치)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ChangesAssociations=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 아이콘 만들기"; Flags: checkedonce
Name: "assoc"; Description: "STEP 파일(.stp, .step)을 마우스 오른쪽 [연결 프로그램] 에 추가"; Flags: checkedonce
Name: "fieldcraft"; Description: "FieldCraft {#FieldCraftVer} 도 같이 받아 설치 — 강도 해석 (유한요소), 약 330 MB, 오픈소스"; GroupDescription: "같이 받을 프로그램 (인터넷으로 받음 · 나중에 프로그램 안 [설치 · 설정 안내] 에서도 가능):"; Flags: unchecked
Name: "serp3d"; Description: "Serpentine3D 도 같이 받아 설치 — Rhino .3dm · SketchUp .skp 열기, 약 125 MB, 오픈소스"; GroupDescription: "같이 받을 프로그램 (인터넷으로 받음 · 나중에 프로그램 안 [설치 · 설정 안내] 에서도 가능):"; Flags: unchecked
Name: "oda"; Description: "ODA File Converter 설치 — AutoCAD DWG 열기 (설치 파일 옆 폴더의 {#OdaMsi}, 인터넷 불필요)"; GroupDescription: "같이 설치할 프로그램 (회사 공유 폴더):"; Flags: checkedonce; Check: FileExists(ExpandConstant('{src}\{#OdaMsi}'))

[Files]
Source: "..\dist\{#AppExe}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\NOTICE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppTitle}"; Filename: "{app}\{#AppExe}.exe"
Name: "{group}\제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppTitle}"; Filename: "{app}\{#AppExe}.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\Applications\{#AppExe}.exe\shell\open\command"; ValueType: string; ValueData: """{app}\{#AppExe}.exe"" ""%1"""; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.stp\OpenWithList\{#AppExe}.exe"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.step\OpenWithList\{#AppExe}.exe"; Flags: uninsdeletekey; Tasks: assoc

[Run]
; FieldCraft: 받은 zip 을 %LOCALAPPDATA%\HanilUnfold\tools\fieldcraft 에 푼다 (프로그램이 이 자리를 저절로 찾는다)
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""$d='{localappdata}\HanilUnfold\tools'; New-Item -ItemType Directory -Force -Path $d | Out-Null; $t=Join-Path $d 'fc_new'; if (Test-Path $t) {{ Remove-Item -Recurse -Force $t }}; Expand-Archive -LiteralPath '{tmp}\{#FieldCraftZip}' -DestinationPath $t -Force; $in=Get-ChildItem $t | Select-Object -First 1; $dst=Join-Path $d 'fieldcraft'; if (Test-Path $dst) {{ Remove-Item -Recurse -Force $dst }}; Move-Item $in.FullName $dst; Remove-Item -Recurse -Force $t"""; StatusMsg: "FieldCraft 푸는 중…"; Flags: runhidden waituntilterminated; Tasks: fieldcraft; Check: FileExists(ExpandConstant('{tmp}\{#FieldCraftZip}'))
; Serpentine3D: 그 설치 프로그램을 조용히 (내 계정에)
Filename: "{tmp}\Serpentine3D-Setup-x86_64.exe"; Parameters: "/VERYSILENT /NORESTART /SUPPRESSMSGBOXES /CURRENTUSER"; StatusMsg: "Serpentine3D 설치 중…"; Flags: waituntilterminated; Tasks: serp3d; Check: FileExists(ExpandConstant('{tmp}\Serpentine3D-Setup-x86_64.exe'))
; ODA 설치 (설치 프로그램 옆 폴더의 MSI) — 조용히, 진행 막대만 (/passive). 관리자 권한이 필요해 UAC 창이 한 번 뜰 수 있다.
Filename: "msiexec.exe"; Parameters: "/i ""{src}\{#OdaMsi}"" /passive /norestart"; StatusMsg: "ODA File Converter 설치 중…"; Flags: waituntilterminated shellexec; Tasks: oda; Check: FileExists(ExpandConstant('{src}\{#OdaMsi}'))
Filename: "{app}\{#AppExe}.exe"; Description: "지금 실행"; Flags: nowait postinstall skipifsilent

[Code]
var
  DownloadPage: TDownloadWizardPage;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), SetupMessage(msgPreparingDesc), nil);
  DownloadPage.ShowBaseNameInsteadOfUrl := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpReady then begin
    DownloadPage.Clear;
    if WizardIsTaskSelected('fieldcraft') then
      DownloadPage.Add('{#FieldCraftUrl}', '{#FieldCraftZip}', '');
    if WizardIsTaskSelected('serp3d') then
      DownloadPage.Add('{#SerpUrl}', 'Serpentine3D-Setup-x86_64.exe', '');
    if (not WizardIsTaskSelected('fieldcraft')) and (not WizardIsTaskSelected('serp3d')) then
      exit;
    DownloadPage.Show;
    try
      try
        DownloadPage.Download;
      except
        if DownloadPage.AbortedByUser then
          Log('같이 받기 그만둠')
        else
          SuppressibleMsgBox('같이 받을 프로그램을 내려받지 못했습니다 (인터넷 · 방화벽 확인). ' +
            '본 프로그램은 그대로 설치되며, 나중에 [설정·도움말 → 설치 · 설정 안내] 에서 다시 받을 수 있습니다.' + #13#10 +
            AddPeriod(GetExceptionMessage), mbInformation, MB_OK, IDOK);
      end;
    finally
      DownloadPage.Hide;
    end;
  end;
end;

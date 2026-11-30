; Aexis Client kurulum programı (Inno Setup 6)
; Derleme: ISCC.exe /DMyAppVersion=1.0.0 installer\AexisClient.iss   ->  installer\Output\AexisClient-Setup.exe
#define MyAppName "Aexis Client"
#define MyAppExe "AexisClient.exe"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

[Setup]
AppId={{7B1F3C52-5A0E-4D2B-9C3A-AE815C0D1E42}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Aexis
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
; "Bu bilgisayar kullanan herkes / sadece benim için" sayfası + hedef dizin sayfası (Gözat)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=AexisClient-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\{#MyAppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  RepairMode: Boolean;

// Kurulu sürümün kaldırıcı komutu (yoksa boş döner)
function InstalledUninstallString(): String;
var
  Key, S: String;
begin
  Result := '';
  Key := ExpandConstant('Software\Microsoft\Windows\CurrentVersion\Uninstall\{#emit SetupSetting("AppId")}_is1');
  if RegQueryStringValue(HKCU, Key, 'UninstallString', S) or
     RegQueryStringValue(HKLM, Key, 'UninstallString', S) then
    Result := S;
end;

// Program zaten kuruluysa: Onar / Kaldır / Vazgeç
function InitializeSetup(): Boolean;
var
  S: String;
  Code: Integer;
  Labels: TArrayOfString;
begin
  Result := True;
  S := InstalledUninstallString();
  if (S = '') or WizardSilent then
    Exit;
  // Not: dizi sabiti satır başına yazılırsa Inno onu bölüm etiketi sanar, o yüzden değişken kullanıyoruz
  SetArrayLength(Labels, 2);
  Labels[0] := 'Onar (yeniden kur)';
  Labels[1] := 'Kaldır';
  case TaskDialogMsgBox('Aexis Client zaten kurulu', 'Ne yapmak istersin?', mbInformation, MB_YESNOCANCEL, Labels, 0) of
    IDYES:
      RepairMode := True;
    IDNO:
      begin
        Exec(RemoveQuotes(S), '', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code);
        Result := False;
      end;
  else
    Result := False;
  end;
end;

// Onarırken karşılama, dizin ve görev sayfalarını atla
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := RepairMode and ((PageID = wpWelcome) or (PageID = wpSelectDir) or (PageID = wpSelectTasks));
end;

// Kaldırırken oyun verilerini de silmek isteyip istemediğini sor
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    if (not UninstallSilent) and
       (MsgBox('Oyun verileri (profiller, modlar, hesaplar, loglar) da silinsin mi?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      DelTree(ExpandConstant('{userappdata}\AexisClient'), True, True, True);
end;

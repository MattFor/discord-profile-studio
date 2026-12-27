; The Windows installer, from dist\Discord Profile Studio: ISCC /DVersion=1.0.0 tools\bundle\windows.iss
#define Name "Discord Profile Studio"
#define Site "https://dps.mattfor.com"

[Setup]
AppId={{7B0C1F5E-0E0B-4C55-9C43-5D6B0B6F3C1A}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name}
AppPublisher=MattFor
AppPublisherURL={#Site}
AppSupportURL=https://github.com/MattFor/discord-profile-studio/issues
VersionInfoVersion={#Version}
SourceDir=..\..
OutputDir=dist
OutputBaseFilename=Discord-Profile-Studio-windows-x64-setup
SetupIconFile=src\discord_profile_studio\assets\icons\icon.ico
UninstallDisplayIcon={app}\{#Name}.exe
UninstallDisplayName={#Name}
WizardStyle=modern dynamic
; For one user, so no question of the system about an administrator
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#Name}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; The window in the tray and a presence in the background keep their files open
CloseApplications=force
RestartApplications=no
ChangesEnvironment=yes
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
#define Language(Code, File) "Name: """ + Code + """; MessagesFile: ""compiler:Languages\" + File + ".isl"""
#emit Language("ar", "Arabic")
#emit Language("bg", "Bulgarian")
#emit Language("ca", "Catalan")
#emit Language("cs", "Czech")
#emit Language("da", "Danish")
#emit Language("de", "German")
#emit Language("es", "Spanish")
#emit Language("fi", "Finnish")
#emit Language("fr", "French")
#emit Language("he", "Hebrew")
#emit Language("hu", "Hungarian")
#emit Language("it", "Italian")
#emit Language("ja", "Japanese")
#emit Language("ko", "Korean")
#emit Language("nl", "Dutch")
#emit Language("no", "Norwegian")
#emit Language("pl", "Polish")
#emit Language("pt", "Portuguese")
#emit Language("ptbr", "BrazilianPortuguese")
#emit Language("ru", "Russian")
#emit Language("sk", "Slovak")
#emit Language("sl", "Slovenian")
#emit Language("sv", "Swedish")
#emit Language("tr", "Turkish")
#emit Language("uk", "Ukrainian")

[Tasks]
Name: "desktop"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
Name: "path"; Description: "dps (PATH)"; Flags: unchecked

[InstallDelete]
; What an older version had and this one has not
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\{#Name}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; The same file and ID as dps menu install, so there is never a second one
Name: "{autoprograms}\{#Name}"; Filename: "{app}\{#Name}.exe"; AppUserModelID: "com.mattfor.discord-profile-studio"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; AppUserModelID: "com.mattfor.discord-profile-studio"; Tasks: desktop

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: path; Check: NotInPath

[Run]
Filename: "{app}\{#Name}.exe"; Description: "{cm:LaunchProgram,{#Name}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; First the entries that lead to the programs, then the programs that still run
Filename: "{app}\dps.exe"; Parameters: "tray autostart --disable"; Flags: runhidden; RunOnceId: "login"
Filename: "{app}\dps.exe"; Parameters: "browser remove"; Flags: runhidden; RunOnceId: "browser"
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""Get-Process | Where-Object Path -like ($PWD.Path + '\*') | Where-Object Name -notlike 'unins*' | Stop-Process -Force"""; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "stop"

[Code]
function UserPath: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Result) then
    Result := '';
end;

function NotInPath: Boolean;
begin
  Result := Pos(';' + Uppercase(ExpandConstant('{app}')) + ';', ';' + Uppercase(UserPath) + ';') = 0;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Whole: string;
  Start: Integer;
begin
  if Step <> usPostUninstall then
    exit;

  Whole := ';' + UserPath + ';';
  Start := Pos(';' + Uppercase(ExpandConstant('{app}')) + ';', Uppercase(Whole));

  if Start > 0 then
  begin
    Delete(Whole, Start, Length(ExpandConstant('{app}')) + 1);
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Copy(Whole, 2, Length(Whole) - 2));
  end;
end;

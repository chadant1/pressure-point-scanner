; Inno Setup script - builds PressurePointScanner-Setup.exe
; Paths are relative to this file. Run build_app.py first (dist\PressurePointScanner\).

#define MyAppName "Pressure Point Scanner"
#define MyAppExe "PressurePointScanner.exe"
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif

[Setup]
AppId={{5E2B9C41-7A3D-4F18-B6E2-91C4D0A7F3B8}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppVerName={#MyAppName} {#AppVersion}
AppPublisher=PressurePointScanner
DefaultDirName={localappdata}\Programs\PressurePointScanner
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PressurePointScanner-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; clear the previous version's libraries so upgrades never mix old and new files
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\PressurePointScanner\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autoprograms}\{#MyAppName} (demo data)"; Filename: "{app}\{#MyAppExe}"; Parameters: "--demo"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

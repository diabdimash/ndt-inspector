; NDT Inspector installer (Inno Setup 6). Built by build_app.py, which passes
;   /DAppVersion=<version.py>  /DSourceDir=<dist\NDT Inspector>  /O<output folder>
;
; Installs for the current user only (no admin prompt) under
; %LOCALAPPDATA%\Programs\NDT Inspector, so the app can update itself. In-app
; updates run this same installer with /VERYSILENT /DIR=<current folder>.
; User data lives in %LOCALAPPDATA%\NDTInspector and is never touched,
; also not by the uninstaller.

#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z (build_app.py does)
#endif
#ifndef SourceDir
  #error Pass /DSourceDir=<built app folder> (build_app.py does)
#endif

#define AppName "NDT Inspector"
#define AppExe "NDT Inspector.exe"

[Setup]
; Never change AppId: it is how Windows and later installers find this install.
AppId={{EE1DFECF-0BF9-46D0-B15D-C0503842FCD7}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Merton Riser
AppCopyright=Copyright (c) 2026 Merton Riser
VersionInfoVersion={#AppVersion}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE.txt
SetupIconFile=..\assets\icon.ico
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
; Held by the running app (views/lifecycle.py): Setup and Uninstall ask the
; user to quit it instead of force-closing it mid-write.
AppMutex=NDTInspectorRunning
CloseApplications=no
OutputBaseFilename=NDT-Inspector-{#AppVersion}-Setup
Compression=lzma2/max
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; The bundle is replaced whole: a file left over from an older version could
; be imported instead of the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Left if the app's "can this folder be updated" check was interrupted
Type: files; Name: "{app}\.ndt_update_write_test"

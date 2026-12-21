; Inno Setup script: builds "Flare-Setup.exe", a classic Next > Next > Finish installer.
; Build on Windows with Inno Setup 6 (free):  iscc installer\Flare.iss
; or let GitHub build it: .github/workflows/build-installer.yml
; The wizard copies Flare and then runs install.ps1, which fetches a private Python and the packages.

#define AppName "Flare"
#define AppVersion "2.0.0"

[Setup]
AppId={{6C1C3F0E-5B7E-4C0B-9A3D-1F2E8A0B7C11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Flare (free and open source)
DefaultDirName={localappdata}\Flare\setup-files
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Flare-Setup
SetupIconFile=flare.ico
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={localappdata}\Flare\flare.ico
LicenseFile=..\LICENSE.txt

[Files]
Source: "..\jobops\*"; DestDir: "{app}\jobops"; Flags: recursesubdirs ignoreversion; Excludes: "__pycache__\*,*.pyc"
Source: "..\installer\*"; DestDir: "{app}\installer"; Flags: ignoreversion; Excludes: "*.iss"
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\install.ps1"""; \
  StatusMsg: "Downloading Python and setting up Flare (2-4 minutes)..."; Flags: waituntilterminated

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c rmdir /s /q ""{localappdata}\Flare\app"" & rmdir /s /q ""{localappdata}\Flare\python"" & del ""{userdesktop}\Flare.lnk"" & del ""{userprograms}\Flare.lnk"""; \
  Flags: runhidden; RunOnceId: "RemoveFlare"

; Built by tools/package.py, which fills build\stage and passes /DVersion.
#define Engine "{app}\runtime\ucrt64\bin\uxplay.exe"
#define PowerShell "{sys}\WindowsPowerShell\v1.0\powershell.exe"

[Setup]
AppId={{6E1C3B52-9B0D-4F0A-9C2B-2D6B7A4E8F31}
AppName=Projection
AppVersion={#Version}
AppPublisher=Getnoscope21
AppPublisherURL=https://github.com/Getnoscope21/Projection
DefaultDirName={autopf}\Projection
DisableProgramGroupPage=yes
; Administrator rights let setup add the firewall rule.
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; The app's single-instance mutex: setup asks for it to be closed first.
AppMutex=MirrorReceiverApp
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\Projection.exe
LicenseFile=..\engine\UxPlay\LICENSE
OutputDir=..\dist
OutputBaseFilename=Projection-Setup-{#Version}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"
Name: firewall; Description: "Allow devices on private networks to connect (Windows Firewall)"

[Files]
Source: "..\build\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Do not leave files from an older version behind.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\runtime"

[Icons]
Name: "{autoprograms}\Projection"; Filename: "{app}\Projection.exe"
Name: "{autodesktop}\Projection"; Filename: "{app}\Projection.exe"; Tasks: desktopicon

[Registry]
; The app creates this when "Start with Windows" is on; remove it on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Mirror Receiver"; Flags: dontcreatekey uninsdeletevalue

[Run]
Filename: "{#PowerShell}"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\allow_firewall.ps1"" -Program ""{#Engine}"""; Flags: runhidden; Tasks: firewall; StatusMsg: "Adding the firewall rule..."
Filename: "{app}\Projection.exe"; Description: "Start Projection"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{#PowerShell}"; Parameters: "-NoProfile -Command ""Get-NetFirewallApplicationFilter -Program '{#Engine}' -ErrorAction SilentlyContinue | Get-NetFirewallRule | Remove-NetFirewallRule"""; Flags: runhidden; RunOnceId: "FirewallRule"

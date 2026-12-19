; Inno Setup 6 script for PocketHID Desktop Companion (v2.0.0)
; Packages the fast-launch PyInstaller --onedir build so PocketHID launches in < 1 second.

#define MyAppName "PocketHID Desktop"
#define MyAppVersion "2.3.0"
#define MyAppPublisher "PocketHID"
#define MyAppExeName "PocketHID-Desktop.exe"

[Setup]
AppId={{9B4E7D21-6C53-4E2A-B74A-7D9C5A01F170}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
SetupIconFile=..\assets\pockethid.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
AppMutex=Local\PocketHID_Desktop_Companion_v1
CloseApplications=yes
RestartApplications=no
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
OutputDir=..\dist
OutputBaseFilename=PocketHID-Desktop-Setup-v{#MyAppVersion}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng trên Desktop"; GroupDescription: "Tùy chọn bổ sung:"
Name: "startup"; Description: "Tự khởi động cùng Windows"; GroupDescription: "Tùy chọn bổ sung:"

[Files]
Source: "..\dist\PocketHID-Desktop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Gỡ cài đặt {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PocketHIDDesktop"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Khởi chạy PocketHID Desktop ngay bây giờ"; Flags: nowait postinstall skipifsilent

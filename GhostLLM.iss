#define MyAppName "GhostLLM"
#define MyAppVersion "1.0.0"

#ifndef VCREDIST
  #define VCREDIST "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Redist\MSVC\v143\vc_redist.x64.exe"
#endif

[Setup]
AppId={{A7C31F82-9D45-4E6B-B8A2-6C1F73D90E54}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\GhostLLM
DefaultGroupName=GhostLLM
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=admin
OutputDir=installer
OutputBaseFilename=GhostLLM-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\GhostLLM.ico
UninstallDisplayIcon={app}\GhostLLM.exe

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "dist\GhostLLM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#VCREDIST}"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\GhostLLM"; Filename: "{app}\GhostLLM.exe"
Name: "{autodesktop}\GhostLLM"; Filename: "{app}\GhostLLM.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\vc_redist.x64.exe"; Parameters: "/install /quiet /norestart"; StatusMsg: "Instalando componentes de Microsoft..."; Flags: waituntilterminated
Filename: "{app}\GhostLLM.exe"; Description: "Iniciar GhostLLM"; Flags: postinstall nowait skipifsilent
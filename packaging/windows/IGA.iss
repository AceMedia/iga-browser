[Setup]
AppId=AceMedia.IGABrowser
AppName=IGA Browser
AppVersion={#IGAVersion}
AppPublisher=AceMedia
AppPublisherURL=https://iga.acemedia.ninja/
AppSupportURL=https://github.com/AceMedia/iga-browser/issues
DefaultDirName={localappdata}\Programs\IGA Browser
DefaultGroupName=IGA Browser
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=IGA-Setup-windows-x64
UninstallDisplayIcon={app}\IGA.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\IGA Browser"; Filename: "{app}\IGA.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\IGA.exe"; Description: "Launch IGA Browser"; Flags: nowait postinstall skipifsilent

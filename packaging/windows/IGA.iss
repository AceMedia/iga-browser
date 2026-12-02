[Setup]
AppId=AceMedia.IGABrowser
AppName=Ace IGA Browser
AppVersion={#IGAVersion}
VersionInfoVersion={#IGANumericVersion}
AppPublisher=AceMedia
VersionInfoCompany=AceMedia
VersionInfoDescription=Ace IGA Browser Setup
VersionInfoProductName=Ace IGA Browser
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
WizardStyle=modern dynamic includetitlebar
WizardImageFile=wizard-panel-light.bmp
WizardSmallImageFile=wizard-mark-light.bmp
WizardImageFileDynamicDark=wizard-panel.bmp
WizardSmallImageFileDynamicDark=wizard-mark.bmp
WizardImageBackColor=#f6eff4
WizardSmallImageBackColor=#f6eff4
WizardImageBackColorDynamicDark=#20151f
WizardSmallImageBackColorDynamicDark=#20151f
SetupIconFile=iga-setup.ico
DisableWelcomePage=no

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\IGA Browser"; Filename: "{app}\IGA.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\IGA.exe"; Description: "Launch IGA Browser"; Flags: nowait postinstall skipifsilent

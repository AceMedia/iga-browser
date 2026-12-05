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
CloseApplications=no
SetupMutex=AceMedia.IGABrowser.Setup

[Files]
Source: "{#Payload}\LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\runtime\*"; DestDir: "{code:InactiveRuntimeDirectory}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Payload}\IGA.exe"; DestDir: "{code:InactiveRuntimeDirectory}"; DestName: "IGA-staged.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\IGA Browser"; Filename: "{app}\IGA.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\IGA.exe"; Description: "Launch IGA Browser"; Flags: nowait postinstall skipifsilent; Check: RuntimeActivated

[UninstallDelete]
Type: files; Name: "{app}\IGA.exe"
Type: files; Name: "{app}\active-runtime.txt"
Type: files; Name: "{app}\active-runtime.pending"

[Code]
const
  MoveReplaceExisting = 1;
  MoveWriteThrough = 8;
  ReparsePoint = $400;
  RuntimeActivationFailed = 20;

var
  RuntimeSlot: String;
  Activated: Boolean;

function RuntimeActivated: Boolean;
begin
  Result := Activated;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if not Activated then
    Result := RuntimeActivationFailed;
end;

procedure FailActivation(Message: String);
begin
  Log(Message);
  RaiseException(Message);
end;

function ActivateFile(OldName, NewName: String; Flags: Longword): Boolean;
  external 'MoveFileExW@kernel32.dll stdcall';

function RuntimeFileAttributes(Name: String): Longword;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function InactiveRuntimeDirectory(Param: String): String;
var
  Active: AnsiString;
  AppDir: String;
begin
  AppDir := ExpandConstant('{app}');
  if RuntimeSlot = '' then begin
    if LoadStringFromFile(AppDir + '\active-runtime.txt', Active) and (Active = 'runtime-a') then
      RuntimeSlot := 'runtime-b'
    else
      RuntimeSlot := 'runtime-a';
  end;
  Result := AppDir + '\' + RuntimeSlot;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  AppDir, Stage, MarkerTemp: String;
  ExitCode: Integer;
begin
  if (CurStep <> ssInstall) and (CurStep <> ssPostInstall) then
    Exit;
  AppDir := ExpandConstant('{app}');
  Stage := InactiveRuntimeDirectory('');
  if CurStep = ssInstall then begin
    if DirExists(Stage) then begin
      if (RuntimeFileAttributes(Stage) and ReparsePoint) <> 0 then
        RaiseException('The inactive IGA runtime points outside its install directory.');
      if not DelTree(Stage, True, True, True) then
        RaiseException('Setup could not clear the inactive IGA runtime.');
    end;
    Log('Preparing inactive IGA runtime ' + RuntimeSlot);
    Exit;
  end;
  if not Exec(Stage + '\pythonw.exe', AddQuotes(Stage + '\launcher.py') + ' --smoke-test', Stage,
              SW_HIDE, ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then
    FailActivation('The new IGA runtime could not start.');
  MarkerTemp := AppDir + '\active-runtime.pending';
  if not SaveStringToFile(MarkerTemp, AnsiString(RuntimeSlot), False) then
    FailActivation('Setup could not prepare the IGA runtime selector.');
  if not ActivateFile(Stage + '\IGA-staged.exe', AppDir + '\IGA.exe', MoveReplaceExisting or MoveWriteThrough) then
    FailActivation('Setup could not replace the IGA launcher.');
  if not ActivateFile(MarkerTemp, AppDir + '\active-runtime.txt', MoveReplaceExisting or MoveWriteThrough) then
    FailActivation('Setup could not switch the active IGA runtime.');
  Activated := True;
  Log('Activated IGA runtime ' + RuntimeSlot);
end;

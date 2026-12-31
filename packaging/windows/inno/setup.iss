; Bundle, Version, and Architecture are supplied by tools/dist/make_inno.py.
[Setup]
AppId={{56622188-4EA8-4220-A944-C81AF5AF3D92}
AppName=Disk Analyzer Free
AppVersion={#Version}
AppPublisher=Disk Analyzer Free contributors
; The MSI owns "Programs\Disk Analyzer Free" and the Start menu folder of that name.
; Separate locations let either installer be removed without breaking the other.
DefaultDirName={localappdata}\Programs\DiskAnalyzerFree
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed={#Architecture}
ArchitecturesInstallIn64BitMode={#Architecture}
MinVersion=10.0.19045
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
; Windows keeps showing the old icon after an update until it is told to refresh.
ChangesAssociations=yes
SetupIconFile=..\dafree.ico
UninstallDisplayIcon={app}\DiskAnalyzerFree.exe
VersionInfoVersion={#FileVersion}
VersionInfoDescription=Disk Analyzer Free Setup

[Tasks]
Name: "addpath"; Description: "Add dafree to PATH"; Flags: unchecked

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Disk Analyzer Free"; Filename: "{app}\DiskAnalyzerFree.exe"

[Run]
Filename: "{app}\DiskAnalyzerFree.exe"; Description: "{cm:LaunchProgram,Disk Analyzer Free}"; Flags: nowait postinstall skipifsilent
; The app updates itself with a silent setup and expects to be opened again.
Filename: "{app}\DiskAnalyzerFree.exe"; Flags: nowait; Check: UpdatesApp

[Code]
const
  EnvironmentKey = 'Environment';
  OwnerKey = 'Software\Disk Analyzer Free\Installer';
  OwnerValue = 'InnoPathEntry';
  SynchronizeAccess = $00100000;
  UpdateWaitMilliseconds = 60000;

function OpenProcess(Access: LongWord; Inherit: Boolean; Process: LongWord): LongWord;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: LongWord; Milliseconds: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: LongWord): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

{ The app passes /UPDATE with its process ID when it starts this setup to update itself. }
function UpdatesApp: Boolean;
begin
  Result := StrToIntDef(ExpandConstant('{param:UPDATE|0}'), 0) > 0;
end;

function InitializeSetup: Boolean;
var
  Process: LongWord;
begin
  Result := True;
  if not UpdatesApp then
    Exit;
  Process := OpenProcess(SynchronizeAccess, False, StrToInt(ExpandConstant('{param:UPDATE|0}')));
  if Process <> 0 then
  begin
    WaitForSingleObject(Process, UpdateWaitMilliseconds);
    CloseHandle(Process);
  end;
end;

function FindPathEntry(const List, Entry: String; var StartAt, StopAt: Integer): Boolean;
var
  Separator: Integer;
  Candidate: String;
begin
  Result := False;
  StartAt := 1;
  while StartAt <= Length(List) do
  begin
    Separator := Pos(';', Copy(List, StartAt, Length(List)));
    if Separator = 0 then
      StopAt := Length(List) + 1
    else
      StopAt := StartAt + Separator - 1;
    Candidate := Trim(Copy(List, StartAt, StopAt - StartAt));
    if CompareText(RemoveBackslashUnlessRoot(Candidate), RemoveBackslashUnlessRoot(Entry)) = 0 then
    begin
      Result := True;
      Exit;
    end;
    StartAt := StopAt + 1;
  end;
end;

function RemoveOwnedPath: Boolean;
var
  PathValue, Entry: String;
  StartAt, StopAt: Integer;
begin
  Result := True;
  if not RegQueryStringValue(HKCU, OwnerKey, OwnerValue, Entry) then
  begin
    Result := not RegValueExists(HKCU, OwnerKey, OwnerValue);
    Exit;
  end;
  if RegQueryStringValue(HKCU, EnvironmentKey, 'Path', PathValue) then
  begin
    if FindPathEntry(PathValue, Entry, StartAt, StopAt) then
    begin
      { Remove one component and its separator without rewriting other entries. }
      if StartAt > 1 then
        StartAt := StartAt - 1
      else if StopAt <= Length(PathValue) then
        StopAt := StopAt + 1;
      Delete(PathValue, StartAt, StopAt - StartAt);
      Result := RegWriteStringValue(HKCU, EnvironmentKey, 'Path', PathValue);
    end;
  end;
  if RegValueExists(HKCU, EnvironmentKey, 'Path') and
     not RegQueryStringValue(HKCU, EnvironmentKey, 'Path', PathValue) then
    Result := False;
  if Result then
    RegDeleteValue(HKCU, OwnerKey, OwnerValue);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if WizardIsTaskSelected('addpath') and (Pos(';', ExpandConstant('{app}')) > 0) then
    Result := 'Choose a folder without a semicolon to add dafree to PATH.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  PathValue, Existing, Entry, OldEntry: String;
  StartAt, StopAt: Integer;
  HadPath: Boolean;
begin
  if (CurStep <> ssPostInstall) or not WizardIsTaskSelected('addpath') then
    Exit;
  Entry := ExpandConstant('{app}');
  if RegQueryStringValue(HKCU, OwnerKey, OwnerValue, OldEntry) then
  begin
    if CompareText(OldEntry, Entry) <> 0 then
      if not RemoveOwnedPath then
        RaiseException('Could not update the previous dafree PATH entry.');
  end
  else if RegValueExists(HKCU, OwnerKey, OwnerValue) then
    RaiseException('Could not read the previous dafree PATH entry.');
  HadPath := RegQueryStringValue(HKCU, EnvironmentKey, 'Path', Existing);
  if not HadPath and RegValueExists(HKCU, EnvironmentKey, 'Path') then
    RaiseException('Could not read the user PATH.');
  if FindPathEntry(Existing, Entry, StartAt, StopAt) then
    Exit;
  PathValue := Entry;
  if Existing <> '' then
    PathValue := Existing + ';' + Entry;
  if not RegWriteStringValue(HKCU, EnvironmentKey, 'Path', PathValue) then
    RaiseException('Could not add dafree to the user PATH.');
  if not RegWriteStringValue(HKCU, OwnerKey, OwnerValue, Entry) then
  begin
    if HadPath then
      RegWriteStringValue(HKCU, EnvironmentKey, 'Path', Existing)
    else
      RegDeleteValue(HKCU, EnvironmentKey, 'Path');
    RaiseException('Could not record the dafree PATH entry.');
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not RemoveOwnedPath then
    Log('Could not remove the dafree PATH entry.');
end;

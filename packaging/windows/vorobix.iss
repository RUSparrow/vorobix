; Windows installer (Inno Setup 6.7). build.py runs it: ISCC /DAppVersion=1.5.0 /DAppDir=... /DOutDir=... vorobix.iss
; Installs for the current user only, no admin rights. Files, shortcuts, the "Installed apps" entry and the
; uninstaller are all done by Inno Setup itself; "Open with" entries are written by Vorobix.exe --register.
;
;   Vorobix-Setup-1.5.0.exe                - installer window
;   Vorobix-Setup-1.5.0.exe /VERYSILENT    - silent install
;   /RUN        - start the player afterwards (the player's own "Update" button)
;   /NODESKTOP  - no desktop shortcut
;   /S          - sent by the "Update" button of versions up to 1.4.3 ("/S /RUN"). Inno Setup has no such switch, so
;                 the window opens, installs without questions and closes by itself

[Setup]
AppId=Vorobix
AppName=Vorobix
AppVersion={#AppVersion}
AppVerName=Vorobix {#AppVersion}
AppPublisher=Vorobix
AppPublisherURL=https://github.com/RUSparrow/vorobix
AppSupportURL=https://github.com/RUSparrow/vorobix/issues
AppCopyright=GPL-3.0-or-later
VersionInfoVersion={#AppVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoDescription=Vorobix installer
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Vorobix
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
ShowLanguageDialog=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern dynamic
SetupIconFile={#IconFile}
UninstallDisplayName=Vorobix
UninstallDisplayIcon={app}\Vorobix.exe
Compression=lzma2/ultra64
SolidCompression=yes
OutputDir={#OutDir}
OutputBaseFilename=Vorobix-Setup-{#AppVersion}
; Windows closes the running player politely (it saves the history), then the files are replaced.
; A log in %TEMP% ("Setup Log ….txt") in case an install goes wrong
SetupLogging=yes
CloseApplications=force
RestartApplications=no
; VLC compares plugin dates with its cache (see PLUGIN_MTIME in build.py): the same moment in every time zone.
TimeStampsInUTC=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "uk"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "id"; MessagesFile: "Indonesian.isl"
Name: "zh"; MessagesFile: "ChineseSimplified.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
; Files of the previous version that the new one may not have
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\vlc"
; The program under its old name; history and settings are stored elsewhere and are kept
Type: filesandordirs; Name: "{localappdata}\Programs\VLC Modern"

[Dirs]
; Inno Setup only removes folders it made itself; after an update from 1.4.3 this one was already there.
; It is removed only when empty, so files the user put there stay.
Name: "{app}"; Flags: uninsalwaysuninstall

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Vorobix"; Filename: "{app}\Vorobix.exe"; AppUserModelID: "Vorobix.Player"
Name: "{userdesktop}\Vorobix"; Filename: "{app}\Vorobix.exe"; AppUserModelID: "Vorobix.Player"; Check: WantDesktopIcon

[Run]
Filename: "{app}\Vorobix.exe"; Parameters: "--register"; Flags: waituntilterminated
Filename: "{app}\Vorobix.exe"; Description: "{cm:LaunchProgram,Vorobix}"; Flags: nowait postinstall skipifsilent; Check: OfferStart
Filename: "{app}\Vorobix.exe"; Flags: nowait; Check: StartAfterSilent

[UninstallRun]
Filename: "{app}\Vorobix.exe"; Parameters: "--unregister"; Flags: waituntilterminated; RunOnceId: "unregister"

[Code]
function HasSwitch(Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

{ An update keeps the person's choice: the desktop shortcut stays only if it was there. }
function WantDesktopIcon: Boolean;
begin
  if HasSwitch('/NODESKTOP') then
    Result := False
  else if HasSwitch('/RUN') then
    Result := FileExists(ExpandConstant('{userdesktop}\Vorobix.lnk'))
  else
    Result := WizardIsTaskSelected('desktopicon');
end;

function StartAfterSilent: Boolean;
begin
  Result := WizardSilent and HasSwitch('/RUN');
end;

function OfferStart: Boolean;
begin
  Result := HasSwitch('/RUN') or not HasSwitch('/S');
end;

function PlayerFileIsBusy: Boolean;
var
  F: TFileStream;
begin
  Result := False;
  if not FileExists(ExpandConstant('{localappdata}\Programs\Vorobix\Vorobix.exe')) then
    exit;
  try
    F := TFileStream.Create(ExpandConstant('{localappdata}\Programs\Vorobix\Vorobix.exe'), fmOpenReadWrite);
    F.Free;
  except
    Result := True;
  end;
end;

{ An update: the player that started us is closing right now, give it up to 15 seconds.
  If it is still open after that, Inno Setup itself offers to close it. }
function InitializeSetup: Boolean;
var
  I: Integer;
begin
  Result := True;
  if HasSwitch('/RUN') then
    for I := 1 to 30 do
    begin
      if not PlayerFileIsBusy then
        break;
      Sleep(500);
    end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := HasSwitch('/S') and (PageID = wpSelectTasks);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if HasSwitch('/S') and not WizardSilent and ((CurPageID = wpReady) or (CurPageID = wpFinished)) then
    { "The button was pressed", put in the queue: right now the window may not be on the screen yet }
    PostMessage(WizardForm.Handle, $0111, 0, WizardForm.NextButton.Handle);
end;

{ The player holds this mutex while it runs (main.py): its files cannot be removed until it is closed. }
function InitializeUninstall: Boolean;
begin
  Result := True;
  while Result and not UninstallSilent and CheckForMutexes('Vorobix.Player.Running') do
    Result := MsgBox(FmtMessage(SetupMessage(msgUninstallAppRunningError), ['Vorobix']), mbError, MB_OKCANCEL) = IDOK;
end;

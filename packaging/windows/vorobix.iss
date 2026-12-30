; Windows installer (Inno Setup 6.7). build.py runs it: ISCC /DAppVersion=1.5.0 /DAppDir=... /DOutDir=... vorobix.iss
; Installs for the current user only, no admin rights. Files, shortcuts, the "Installed apps" entry and the
; uninstaller are all done by Inno Setup itself; "Open with" entries are written by Vorobix.exe --register.
;
;   Vorobix-Setup-1.5.0.exe                - installer window
;   Vorobix-Setup-1.5.0.exe /VERYSILENT    - silent install
;   /RUN        - start the player afterwards (the player's own "Update" button)
;   /NODESKTOP  - no desktop shortcut
;   /S          - the silent switch of versions up to 1.4.3: their "Update" button starts us with "/S /RUN"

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

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Vorobix"; Filename: "{app}\Vorobix.exe"; AppUserModelID: "Vorobix.Player"
Name: "{userdesktop}\Vorobix"; Filename: "{app}\Vorobix.exe"; AppUserModelID: "Vorobix.Player"; Check: WantDesktopIcon

[Run]
Filename: "{app}\Vorobix.exe"; Parameters: "--register"; Flags: waituntilterminated
Filename: "{app}\Vorobix.exe"; Description: "{cm:LaunchProgram,Vorobix}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Vorobix.exe"; Flags: nowait; Check: HasSwitch('/RUN')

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

{ Old "/S": start this same installer again with Inno Setup's own silent switch. }
function InitializeSetup: Boolean;
var
  Params: String;
  Code: Integer;
begin
  Result := True;
  if HasSwitch('/S') and not WizardSilent then
  begin
    Params := '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART';
    if HasSwitch('/RUN') then
      Params := Params + ' /RUN';
    if HasSwitch('/NODESKTOP') then
      Params := Params + ' /NODESKTOP';
    Exec(ExpandConstant('{srcexe}'), Params, '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code);
    Result := False;
  end;
end;

{ The player holds this mutex while it runs (main.py): its files cannot be removed until it is closed. }
function InitializeUninstall: Boolean;
begin
  Result := True;
  while Result and not UninstallSilent and CheckForMutexes('Vorobix.Player.Running') do
    Result := MsgBox(FmtMessage(SetupMessage(msgUninstallAppRunningError), ['Vorobix']), mbError, MB_OKCANCEL) = IDOK;
end;

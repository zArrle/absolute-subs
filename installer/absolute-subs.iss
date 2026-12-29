; Inno Setup: one file that installs the program for the current user.  ISCC /DVersion=1.0.0 installer\absolute-subs.iss
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{6E0B7C52-3B0C-4A53-9C0B-5F1D9A7F2E11}
AppName=Absolute Subs
AppVersion={#Version}
AppVerName=Absolute Subs {#Version}
AppPublisher=zArrle
AppPublisherURL=https://github.com/zArrle/absolute-subs
AppSupportURL=https://github.com/zArrle/absolute-subs/issues
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\Absolute Subs
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
UsePreviousTasks=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=Absolute-Subs-Setup
SetupIconFile=..\absolutesubs\icon.ico
UninstallDisplayIcon={app}\Absolute Subs.exe
UninstallDisplayName=Absolute Subs
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
en.Startup=Start with Windows: it waits for the game beside the clock
ru.Startup=Запускать вместе с Windows: ждёт игру в углу у часов
de.Startup=Mit Windows starten: wartet neben der Uhr auf das Spiel
fr.Startup=Démarrer avec Windows : attend le jeu à côté de l'horloge
es.Startup=Iniciar con Windows: espera al juego junto al reloj
pt.Startup=Iniciar com o Windows: espera o jogo ao lado do relógio
it.Startup=Avvia con Windows: attende il gioco accanto all'orologio
tr.Startup=Windows ile başlat: saatin yanında oyunu bekler
ja.Startup=Windows と同時に起動し、時計の横でゲームを待つ

[Tasks]
; asked once: later it is a setting of the program
Name: startup; Description: "{cm:Startup}"; Check: IsNew

[Files]
Source: "..\dist\Absolute Subs\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; files of an older version that the new one doesn't have
Type: filesandordirs; Name: "{app}\program"
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Absolute Subs"; Filename: "{app}\Absolute Subs.exe"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Absolute Subs"; ValueData: """{app}\Absolute Subs.exe"" --tray"; Tasks: startup; Flags: uninsdeletevalue
; whichever way it was turned on: gone with the program
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Absolute Subs"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Absolute Subs.exe"; Description: "{cm:LaunchProgram,Absolute Subs}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Absolute Subs"

[Code]
var
  New: Boolean;

function InitializeSetup: Boolean;
begin
  New := not FileExists(ExpandConstant('{localappdata}\Programs\Absolute Subs\Absolute Subs.exe'));
  Result := True;
end;

function IsNew: Boolean;
begin
  Result := New;
end;

procedure CloseIt;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "Absolute Subs.exe"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(300);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseIt;
  Result := '';
end;

function InitializeUninstall: Boolean;
begin
  CloseIt;
  Result := True;
end;

{ Windows writes down which programs have said something beside the clock }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Names: TArrayOfString;
  I: Integer;
  Name: String;
begin
  if (CurUninstallStep = usPostUninstall) and RegGetSubkeyNames(HKCU, 'Software\Classes\AppUserModelId', Names) then
    for I := 0 to GetArrayLength(Names) - 1 do
      if (Pos('NotifyIconGeneratedAumid_', Names[I]) = 1)
        and RegQueryStringValue(HKCU, 'Software\Classes\AppUserModelId\' + Names[I], 'DisplayName', Name)
        and (Name = 'Absolute Subs') then
      begin
        RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\AppUserModelId\' + Names[I]);
        RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Notifications\Settings\' + Names[I]);
      end;
end;

; Установщик «Arbitrum: Приставы» (Inno Setup 6)
; Установка в профиль пользователя без прав администратора.
; Собственный AppId и AppMutex — полностью независим от основного Арбитрума.

#define MyAppName "Arbitrum: Приставы"
#define MyAppShortcutName "Arbitrum Приставы"
#define MyAppVersion "1.0.1"
#define MyAppPublisher "YNGVLD11"
#define MyAppURL "https://github.com/YNGVLD11/Arbitrum-fssp"
#define MyAppExeName "ArbitrumFSSP.exe"
#define MyAppSourceDir SourcePath + "\dist\ArbitrumFSSPApp"

[Setup]
AppId={{9E4B7C12-3D5A-4B8F-A129-7F0C8E6142B9}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\ArbitrumFSSP
DisableDirPage=yes
DisableProgramGroupPage=yes
AlwaysShowComponentsList=no
AlwaysShowDirOnReadyPage=no
AlwaysShowGroupOnReadyPage=no
OutputBaseFilename=ArbitrumFSSPSetup
OutputDir={#SourcePath}\dist
SetupIconFile={#SourcePath}\assets\app_icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
AppMutex=ArbitrumFSSPSingleInstanceMutex

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Dirs]
Name: "{userappdata}\ArbitrumFSSP\data"

[Files]
Source: "{#MyAppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: files; Name: "{autodesktop}\Arbitrum"
Type: files; Name: "{autoprograms}\Arbitrum"

[Icons]
Name: "{autoprograms}\{#MyAppShortcutName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppShortcutName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { Удаляем только собственную папку ArbitrumFSSP — основная база Arbitrum никогда не трогается }
    DataDir := ExpandConstant('{userappdata}\ArbitrumFSSP');
    if DirExists(DataDir) then
    begin
      if MsgBox('Удалить локальную базу ИП, справочник ОСП и журнал отправок?' + #13#10 +
                'Они находятся в: ' + DataDir + #13#10#13#10 +
                'Основная база Арбитрума затронута не будет.' + #13#10 +
                'Если планируете установить программу снова, ответьте «Нет».',
                mbConfirmation, MB_YESNO) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;

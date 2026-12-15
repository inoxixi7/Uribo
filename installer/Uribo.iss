; Build with: ISCC installer\Uribo.iss   (after build.ps1 has produced dist\Uribo)
; The names and the AppId repeat branding.py; tests/test_branding.py checks that they agree.
#ifndef MyAppVersion
  #define VersionFile FileOpen(AddBackslash(SourcePath) + "..\version.py")
  #define VersionLine FileRead(VersionFile)
  #expr FileClose(VersionFile)
  #define MyAppVersion Copy(VersionLine, Pos('"', VersionLine) + 1, RPos('"', VersionLine) - Pos('"', VersionLine) - 1)
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Uribo"
#endif
; The Windows version resource takes four numbers only, so "2.1.0-beta.1" is recorded there as 2.1.0.0.
#if Pos("-", MyAppVersion) > 0
  #define MyAppNumericVersion Copy(MyAppVersion, 1, Pos("-", MyAppVersion) - 1)
#else
  #define MyAppNumericVersion MyAppVersion
#endif
#define MyAppName "Uribo"
#define MyAppPublisher "inoxixi7"
#define MyAppURL "https://github.com/inoxixi7/ClassicDrop"

[Setup]
AppId={{437F8D47-16A3-4418-8EA2-CB00DF00AF17}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppNumericVersion}.0
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=UriboSetup-v{#MyAppVersion}
SetupIconFile=..\ClassicDrop.ico
LicenseFile=..\LICENSE
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppName}.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; English, or Chinese when Windows is in Chinese (Inno matches the primary language, so Traditional Chinese too).
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
; Not bundled with Inno Setup 6: the translation from issrc tag is-6_7_4, Files/Languages/Unofficial.
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Files of an older version that the new one no longer ships.
Type: filesandordirs; Name: "{app}\_internal"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppName}.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppName}.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppName}.exe"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: postinstall nowait

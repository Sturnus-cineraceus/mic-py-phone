; Copyright (c) 2026 frontier lord
; SPDX-License-Identifier: GPL-3.0-or-later

[Setup]
AppId=LiveSubtitleGenerator
AppName=Live Subtitle Generator
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Live Subtitle Generator
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.19045
UninstallDisplayIcon={app}\LiveSubtitleGenerator.exe
Compression=lzma2
SolidCompression=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
english.VCRuntime=Install or update the Microsoft Visual C++ v14 Redistributable (x64).
english.WebViewRuntime=Install the Microsoft Edge WebView2 Evergreen Runtime.
english.RuntimeInstructions=%1%n%nOpen the official Microsoft page? After installing the runtime, click Back and try again. Restart Windows first if requested.
english.IntelDownload=Downloading Intel OpenMP from NuGet…
english.IntelError=Could not install Intel OpenMP from NuGet. Check your internet connection and try again.
japanese.VCRuntime=Microsoft Visual C++ v14 再頒布可能パッケージ（x64）をインストールまたは更新してください。
japanese.WebViewRuntime=Microsoft Edge WebView2 Evergreen Runtime をインストールしてください。
japanese.RuntimeInstructions=%1%n%nMicrosoft の公式ページを開きますか？ ランタイムの導入後、「戻る」を押してインストールを再試行してください。再起動を求められた場合は、先に Windows を再起動してください。
japanese.IntelDownload=NuGet から Intel OpenMP をダウンロードしています…
japanese.IntelError=NuGet から Intel OpenMP を導入できませんでした。インターネット接続を確認して再試行してください。

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
#if NumpyAlias != ""
Source: "{sys}\msvcp140.dll"; DestDir: "{app}\_internal\numpy.libs"; DestName: "{#NumpyAlias}"; Flags: external ignoreversion
#endif
#if NeedsIntel == "1"
Source: "{tmp}\runtimes\win-x64\native\libiomp5md.dll"; DestDir: "{app}\_internal\ctranslate2"; Flags: external ignoreversion; Check: InstallIntelFiles
Source: "{tmp}\license.txt"; DestDir: "{app}\_internal\licenses\intel-openmp"; Flags: external ignoreversion; Check: InstallIntelFiles
Source: "{tmp}\share\doc\compiler\licensing\openmp\third-party-programs.txt"; DestDir: "{app}\_internal\licenses\intel-openmp"; Flags: external ignoreversion; Check: InstallIntelFiles
#endif

[INI]
Filename: "{app}\installed.ini"; Section: "Installation"; Key: "Installed"; String: "1"

[Icons]
Name: "{userprograms}\Live Subtitle Generator"; Filename: "{app}\LiveSubtitleGenerator.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\LiveSubtitleGenerator.exe"; Description: "{cm:LaunchProgram,Live Subtitle Generator}"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\installed.ini"

[Code]
const
  EdgeClient = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  VCRuntimePage = 'https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist';
  WebViewRuntimePage = 'https://developer.microsoft.com/microsoft-edge/webview2/';

function HasVCRuntimeFile(const Name: String): Boolean;
var
  Version: Int64;
begin
  Result := GetPackedVersion(ExpandConstant('{sys}\' + Name), Version) and
    (ComparePackedVersion(Version, PackVersionComponents(14, 50, 35719, 0)) >= 0);
end;

function HasWebViewRuntime(RootKey: Integer): Boolean;
var
  Version: String;
  PackedVersion: Int64;
begin
  Result := RegQueryStringValue(RootKey, EdgeClient, 'pv', Version) and
    StrToVersion(Version, PackedVersion) and (PackedVersion > 0);
end;

function GuideRuntime(const MessageKey, URL: String): String;
var
  ErrorCode: Integer;
begin
  Result := CustomMessage(MessageKey);
  if not WizardSilent and
    (SuppressibleMsgBox(FmtMessage(CustomMessage('RuntimeInstructions'), [Result]),
      mbConfirmation, MB_YESNO, IDNO) = IDYES) then
    ShellExec('open', URL, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
  Result := Result + #13#10 + URL;
end;

#if NeedsIntel == "1"
const
  IntelPackage = 'https://api.nuget.org/v3-flatcontainer/intelopenmp.redist.win/2025.3.0.640/intelopenmp.redist.win.2025.3.0.640.nupkg';
  IntelPackageHash = 'a4212c4aec3e528864d56d8b0c87103cd5c21a888d1985124909a1f85624a449';
  IntelDllHash = '982233366b0afcda1e0f55a0b134097e35b779613f54ddb69e685e6cd06b755f';
var
  NeedsIntelFiles: Boolean;

function InstallIntelFiles: Boolean;
begin
  Result := NeedsIntelFiles;
end;

function HasIntelRuntime: Boolean;
var
  Dll: String;
begin
  Dll := ExpandConstant('{app}\_internal\ctranslate2\libiomp5md.dll');
  Result := FileExists(Dll) and (CompareText(GetSHA256OfFile(Dll), IntelDllHash) = 0) and
    FileExists(ExpandConstant('{app}\_internal\licenses\intel-openmp\license.txt')) and
    FileExists(ExpandConstant('{app}\_internal\licenses\intel-openmp\third-party-programs.txt'));
end;

procedure DownloadIntelRuntime;
var
  ErrorCode: Integer;
  DownloadPage: TDownloadWizardPage;
begin
  DownloadPage := CreateDownloadPage('Intel OpenMP', CustomMessage('IntelDownload'), nil);
  DownloadPage.Add(IntelPackage, 'intel-openmp.zip', IntelPackageHash);
  DownloadPage.Show;
  try
    DownloadPage.Download;
    if not Exec(ExpandConstant('{sys}\tar.exe'),
      '-xf intel-openmp.zip runtimes/win-x64/native/libiomp5md.dll license.txt ' +
      'share/doc/compiler/licensing/openmp/third-party-programs.txt',
      ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ErrorCode) or (ErrorCode <> 0) then
      RaiseException('Cannot extract Intel OpenMP. tar exit code: ' + IntToStr(ErrorCode));
  finally
    DownloadPage.Hide;
  end;
end;
#endif

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not (HasVCRuntimeFile('msvcp140.dll') and HasVCRuntimeFile('msvcp140_1.dll') and
    HasVCRuntimeFile('vcruntime140.dll') and HasVCRuntimeFile('vcruntime140_1.dll')) then
    Result := GuideRuntime('VCRuntime', VCRuntimePage)
  else if not (HasWebViewRuntime(HKLM32) or HasWebViewRuntime(HKCU)) then
    Result := GuideRuntime('WebViewRuntime', WebViewRuntimePage)
#if NeedsIntel == "1"
  else begin
    try
      NeedsIntelFiles := not HasIntelRuntime;
      if NeedsIntelFiles then
        DownloadIntelRuntime;
    except
      Log(GetExceptionMessage);
      Result := CustomMessage('IntelError');
    end;
  end
#endif
  ;
end;

; This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
; distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
;
; DadsFam Meerkat for Windows: installs for this person only, with no administrator password, always into
; %LOCALAPPDATA%\Programs\DadsFam Meerkat (a folder given with /D= is not used: the uninstaller removes only the files
; it put there, and the folder when it is then empty). The engine is never in here: on the first start the "Getting DadsFam Meerkat
; ready" window downloads ungoogled-chromium's own build and checks it (the last page of this installer starts that).
;   makensis -DVERSION=1.0.0 -DSTAGE=folder -DICON=app.ico -DOUTFILE=DadsFam-Meerkat-Setup-1.0.0.exe dadsfam-meerkat.nsi
; Quiet updates (the starter runs these after the updater checked DadsFam's signature): Setup.exe /S /START
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"

!define APP "DadsFam Meerkat"
!define EXE "DadsFam Meerkat.exe"
!define UNEXE "Uninstall DadsFam Meerkat.exe"
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\DadsFam Meerkat"
!define CLIENT "Software\Clients\StartMenuInternet\DadsFam Meerkat"
!define PROGID "DadsFamMeerkatHTML"
!define DATA "$LOCALAPPDATA\DadsFam Meerkat"
!define PY '"$INSTDIR\python\python.exe" -I -B "$INSTDIR\app\run.py"'

Name "${APP}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\DadsFam Meerkat"
BrandingText "DadsFam"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "CompanyName" "DadsFam"
VIAddVersionKey "FileDescription" "${APP} installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "DadsFam. Mozilla Public License 2.0"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "DadsFam Meerkat ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "A private, safe web browser with DadsFam's Shield.$\r$\n$\r$\nIt is installed for you only and needs no administrator password. When it starts for the first time it fetches its engine from ungoogled-chromium (about 200 MB) and checks it before it is used."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Start DadsFam Meerkat now"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Var Start

Function .onInit
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/START" $R1
  ${IfNot} ${Errors}
    StrCpy $Start 1
  ${EndIf}
  ; always the same folder, whatever /D= says (see the top)
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\DadsFam Meerkat"
  ; (Smart App Control: with it on, Windows blocks this unsigned installer before any of this runs, so the README and
  ; the download page explain it, not this installer.)
FunctionEnd

Function un.onInit
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\DadsFam Meerkat"
FunctionEnd

Section "DadsFam Meerkat"
  SetOutPath "$INSTDIR"
  ; the update watcher of the version that is installed keeps its Python open: it stops (the browser goes on)
  ${If} ${FileExists} "$INSTDIR\python\python.exe"
    nsExec::Exec '${PY} stop-helpers'
    Pop $0
  ${EndIf}
  ; a starter that is running can be renamed, not replaced
  Delete "$INSTDIR\${EXE}.old"
  ${If} ${FileExists} "$INSTDIR\${EXE}"
    Rename "$INSTDIR\${EXE}" "$INSTDIR\${EXE}.old"
  ${EndIf}
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\layer"
  RMDir /r "$INSTDIR\python"
  File /r "${STAGE}\*"
  Delete "$INSTDIR\${EXE}.old"
  WriteUninstaller "$INSTDIR\${UNEXE}"

  ; Settings > Apps
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegStr HKCU "${UNINST}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST}" "Publisher" "DadsFam"
  WriteRegStr HKCU "${UNINST}" "URLInfoAbout" "https://dadsfam.co.za/"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "${UNINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\${UNEXE}"'
  WriteRegStr HKCU "${UNINST}" "QuietUninstallString" '"$INSTDIR\${UNEXE}" /S'
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
  WriteRegDWORD HKCU "${UNINST}" "EstimatedSize" $0

  ; a browser Windows knows about, so that it can be picked in Settings > Default apps (through the starter, which
  ; brings DadsFam's layer; the engine's own "make default" is turned off by policy for that reason)
  WriteRegStr HKCU "Software\Classes\${PROGID}" "" "DadsFam Meerkat web page"
  WriteRegStr HKCU "Software\Classes\${PROGID}" "FriendlyTypeName" "DadsFam Meerkat web page"
  WriteRegStr HKCU "Software\Classes\${PROGID}\DefaultIcon" "" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "Software\Classes\${PROGID}\shell\open\command" "" '"$INSTDIR\${EXE}" --single-argument %1'
  WriteRegStr HKCU "${CLIENT}" "" "${APP}"
  WriteRegStr HKCU "${CLIENT}\DefaultIcon" "" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "${CLIENT}\shell\open\command" "" '"$INSTDIR\${EXE}"'
  WriteRegStr HKCU "${CLIENT}\Capabilities" "ApplicationName" "${APP}"
  WriteRegStr HKCU "${CLIENT}\Capabilities" "ApplicationDescription" "A private, safe web browser with DadsFam's Shield"
  WriteRegStr HKCU "${CLIENT}\Capabilities" "ApplicationIcon" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "${CLIENT}\Capabilities\StartMenu" "StartMenuInternet" "${APP}"
  WriteRegStr HKCU "${CLIENT}\Capabilities\URLAssociations" "http" "${PROGID}"
  WriteRegStr HKCU "${CLIENT}\Capabilities\URLAssociations" "https" "${PROGID}"
  WriteRegStr HKCU "${CLIENT}\Capabilities\FileAssociations" ".htm" "${PROGID}"
  WriteRegStr HKCU "${CLIENT}\Capabilities\FileAssociations" ".html" "${PROGID}"
  WriteRegStr HKCU "${CLIENT}\Capabilities\FileAssociations" ".xhtml" "${PROGID}"
  WriteRegStr HKCU "Software\RegisteredApplications" "${APP}" "${CLIENT}\Capabilities"
  ; the helper that brings things over from DadsFam Browser: only Meerkat's own extension may talk to it
  WriteRegStr HKCU "Software\Chromium\NativeMessagingHosts\za.co.dadsfam.meerkat" "" "$INSTDIR\layer\bring-host-windows.json"
  WriteRegStr HKCU "Software\Classes\.htm\OpenWithProgids" "${PROGID}" ""
  WriteRegStr HKCU "Software\Classes\.html\OpenWithProgids" "${PROGID}" ""

  ; DadsFam's policies, in DadsFam's own key under HKEY_CURRENT_USER (the engine was changed to read that key, so no
  ; administrator is needed and other Chromium browsers on this computer are not touched)
  nsExec::ExecToLog '${PY} apply-policies'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONEXCLAMATION|MB_OK "DadsFam's settings couldn't be put in place (error $0). Please install DadsFam Meerkat again." /SD IDOK
  ${EndIf}

  ; shortcuts carry the engine's taskbar name, so a pinned DadsFam Meerkat and its windows are one icon
  ${If} ${Silent}
    ExecWait '"$INSTDIR\${EXE}" --shortcuts'
  ${Else}
    ExecWait '"$INSTDIR\${EXE}" --shortcuts --desktop'
  ${EndIf}
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
  ${If} $Start == 1
    Exec '"$INSTDIR\${EXE}"'
  ${EndIf}
SectionEnd

Section "Uninstall"
  ; the browser has to be closed first (its engine folder is in use); the update watcher just stops
  ${If} ${FileExists} "$INSTDIR\python\python.exe"
    nsExec::Exec '${PY} stop-helpers --browsers'
    Pop $0
    ${If} $0 == 3
      MessageBox MB_ICONINFORMATION|MB_OK "Please close DadsFam Meerkat first, then remove it again." /SD IDOK
      Abort
    ${EndIf}
    nsExec::Exec '${PY} remove-policies'
    Pop $0
  ${EndIf}
  DeleteRegKey HKCU "Software\DadsFam\Meerkat"
  DeleteRegKey HKCU "Software\Chromium\NativeMessagingHosts\za.co.dadsfam.meerkat"
  DeleteRegKey /ifempty HKCU "Software\Chromium\NativeMessagingHosts"
  DeleteRegKey /ifempty HKCU "Software\Chromium"
  DeleteRegKey /ifempty HKCU "Software\DadsFam"
  DeleteRegKey HKCU "${UNINST}"
  DeleteRegKey HKCU "${CLIENT}"
  DeleteRegKey HKCU "Software\Classes\${PROGID}"
  DeleteRegValue HKCU "Software\RegisteredApplications" "${APP}"
  DeleteRegValue HKCU "Software\Classes\.htm\OpenWithProgids" "${PROGID}"
  DeleteRegValue HKCU "Software\Classes\.html\OpenWithProgids" "${PROGID}"
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$SMPROGRAMS\Make DadsFam Meerkat my default browser.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  ; only what the installer put there, then the folder itself if nothing else is in it
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\layer"
  RMDir /r "$INSTDIR\python"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\${EXE}.old"
  Delete "$INSTDIR\bring-host.bat"
  Delete "$INSTDIR\release-key.pem"
  Delete "$INSTDIR\VERSION"
  Delete "$INSTDIR\PACKAGE"
  Delete "$INSTDIR\stoplist.json"
  Delete "$INSTDIR\stoplist.json.sig"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\NOTICE.txt"
  Delete "$INSTDIR\${UNEXE}"
  RMDir "$INSTDIR"
  ; this person's engines and the updater's files go; their profile ("User Data": bookmarks, passwords, Shield
  ; numbers) stays, as it would for any browser
  RMDir /r "${DATA}\engines"
  RMDir /r "${DATA}\downloads"
  RMDir /r "${DATA}\updates"
  RMDir /r "${DATA}\exts"
  RMDir /r "${DATA}\ublock"
  Delete "${DATA}\github-cache.json"
  Delete "${DATA}\stoplist.json"
  Delete "${DATA}\stoplist.json.sig"
  Delete "${DATA}\state.json"
  Delete "${DATA}\status.json"
  Delete "${DATA}\current.txt"
  Delete "${DATA}\update.log"
  Delete "${DATA}\update.log.old"
  Delete "${DATA}\update.lock"
  Delete "${DATA}\watch.lock"
  Delete "${DATA}\watch.pids"
  Delete "${DATA}\offer.lock"
  Delete "${DATA}\bring-over.json"
  Delete "${DATA}\bring-over.lock"
  RMDir "${DATA}"
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

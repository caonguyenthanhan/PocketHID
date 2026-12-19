; PocketHID Desktop v3.0.0 — NSIS Lifecycle Hooks
; Prevents "Error opening file for writing" when upgrading or uninstalling while
; PocketHID-Desktop.exe or its PyInstaller child PocketHID-Service.exe (and DLLs
; inside $INSTDIR\service\_internal\) are still running or briefly held by AV.
;
; User data under %USERPROFILE%\.pockethid is intentionally preserved on uninstall.

!macro _PocketHID_CheckFileWritable _FILE_PATH _RESULT_VAR _UID
  StrCpy ${_RESULT_VAR} 1
  IfFileExists "${_FILE_PATH}" 0 _ph_cfw_done_${_UID}
    ClearErrors
    FileOpen $R9 "${_FILE_PATH}" a
    IfErrors _ph_cfw_locked_${_UID} _ph_cfw_open_${_UID}
  _ph_cfw_locked_${_UID}:
    StrCpy ${_RESULT_VAR} 0
    Goto _ph_cfw_done_${_UID}
  _ph_cfw_open_${_UID}:
    FileClose $R9
  _ph_cfw_done_${_UID}:
!macroend

!macro _PocketHID_StopAndWaitUnlocked _TAG
  Push $R0
  Push $R1
  Push $R2
  Push $R3
  Push $R4
  Push $R9

  ; 1. Politely request termination first (no flashing console window via nsExec)
  nsExec::Exec 'taskkill /IM "PocketHID-Desktop.exe" /T'
  Pop $R0
  nsExec::Exec 'taskkill /IM "PocketHID-Service.exe" /T'
  Pop $R0
  Sleep 1200

  ; 2. Force-kill if either process is still alive (main window hides to tray on WM_CLOSE)
  nsExec::Exec 'taskkill /F /IM "PocketHID-Desktop.exe" /T'
  Pop $R0
  nsExec::Exec 'taskkill /F /IM "PocketHID-Service.exe" /T'
  Pop $R0

  ; 3. Poll until OS and AV release write locks on target executables & core DLLs (up to ~15s)
  StrCpy $R1 0
  _ph_unlock_loop_${_TAG}:
    IntOp $R1 $R1 + 1
    StrCpy $R2 1

    ; Retry force-kill on iterations 3 and 8 in case a lingering child held a handle
    IntCmp $R1 3 _ph_recheck_kill_${_TAG} _ph_skip_kill_${_TAG} _ph_skip_kill_${_TAG}
  _ph_recheck_kill_${_TAG}:
    nsExec::Exec 'taskkill /F /IM "PocketHID-Desktop.exe" /T'
    Pop $R0
    nsExec::Exec 'taskkill /F /IM "PocketHID-Service.exe" /T'
    Pop $R0
    Goto _ph_checks_${_TAG}

  _ph_skip_kill_${_TAG}:
    IntCmp $R1 8 _ph_recheck_kill_${_TAG} _ph_checks_${_TAG} _ph_checks_${_TAG}

  _ph_checks_${_TAG}:
    ; Check shell executable
    !insertmacro _PocketHID_CheckFileWritable "$INSTDIR\PocketHID-Desktop.exe" $R4 "${_TAG}_shell"
    StrCmp $R4 "0" 0 _ph_chk_svc_${_TAG}
      StrCpy $R2 0

  _ph_chk_svc_${_TAG}:
    ; Check service executable
    !insertmacro _PocketHID_CheckFileWritable "$INSTDIR\service\PocketHID-Service.exe" $R4 "${_TAG}_svc"
    StrCmp $R4 "0" 0 _ph_chk_py_${_TAG}
      StrCpy $R2 0

  _ph_chk_py_${_TAG}:
    ; Check PyInstaller internal Python runtime DLLs
    IfFileExists "$INSTDIR\service\_internal\python3*.dll" 0 _ph_skip_py_${_TAG}
      FindFirst $R0 $R3 "$INSTDIR\service\_internal\python3*.dll"
    _ph_py_loop_${_TAG}:
      StrCmp $R3 "" _ph_py_done_${_TAG}
      !insertmacro _PocketHID_CheckFileWritable "$INSTDIR\service\_internal\$R3" $R4 "${_TAG}_pydll"
      StrCmp $R4 "0" 0 _ph_py_next_${_TAG}
        StrCpy $R2 0
    _ph_py_next_${_TAG}:
      FindNext $R0 $R3
      Goto _ph_py_loop_${_TAG}
    _ph_py_done_${_TAG}:
      FindClose $R0
  _ph_skip_py_${_TAG}:

    ; Exit loop once all checked binaries are writable
    StrCmp $R2 "1" _ph_unlock_done_${_TAG}

    ; Give up after 30 retries (~15 seconds) so installer never hangs indefinitely
    IntCmp $R1 30 _ph_unlock_done_${_TAG} 0 _ph_unlock_done_${_TAG}
    Sleep 500
    Goto _ph_unlock_loop_${_TAG}

  _ph_unlock_done_${_TAG}:

  Pop $R9
  Pop $R4
  Pop $R3
  Pop $R2
  Pop $R1
  Pop $R0
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro _PocketHID_StopAndWaitUnlocked "PREINSTALL"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro _PocketHID_StopAndWaitUnlocked "PREUNINSTALL"
!macroend

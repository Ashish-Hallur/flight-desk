@echo off
setlocal
pushd "%~dp0" || exit /b 1
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File ".\start.ps1"
if errorlevel 1 (
  echo Couldn't start Flight Desk. If scripts are blocked, ask your administrator about local PowerShell access.
  if not defined FLIGHT_DESK_TEST pause
  popd
  exit /b 1
)
popd
exit /b 0

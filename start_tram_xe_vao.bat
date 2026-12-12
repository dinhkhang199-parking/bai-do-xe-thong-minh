@echo off
setlocal
cd /d "%~dp0"
set "CAMO=%ProgramFiles(x86)%\Camo Studio\CamoStudio.exe"
if not exist "%CAMO%" set "CAMO=%ProgramFiles%\Camo Studio\CamoStudio.exe"
if exist "%CAMO%" (
    tasklist /fi "IMAGENAME eq CamoStudio.exe" /nh | find /i "CamoStudio.exe" >nul
    if errorlevel 1 start "" "%CAMO%"
) else (
    echo Camo Studio was not found. For an iPhone, open Camo Studio on this PC.
)
call start.bat

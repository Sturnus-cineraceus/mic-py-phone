@echo off
setlocal
cd /d "%~dp0.."
if not exist build\voice mkdir build\voice
for /f "usebackq delims=" %%v in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%v"
if not defined VSROOT exit /b 1
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" || exit /b 1
pushd build\voice
cl /nologo /std:c++17 /O2 /EHsc /MD /LD /DNDEBUG /DNOMINMAX /D_USE_MATH_DEFINES /I..\..\native\vendor ..\..\native\voice.cpp /link /OUT:pymic_voice.dll /Brepro
exit /b %errorlevel%

@echo off
setlocal
rem Run from any directory. No SDK edits or Python required.
pushd "%~dp0..\..\.."
if not exist "research\target-test\local\windows-probe" mkdir "research\target-test\local\windows-probe"
call :probe > "research\target-test\experiments\host-probes-windows.txt" 2>&1
set "probe_result=%errorlevel%"
type "research\target-test\experiments\host-probes-windows.txt"
popd
exit /b %probe_result%

:probe
echo Native Windows MSVC original-header ABI and RNG probe
echo Source baseline 800752fd81d8d6765fc2dc48584e3ded7f353289
echo %date% %time%
ver
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvarsall.bat" amd64 -vcvars_ver=14.40.33807
if errorlevel 1 exit /b 1
where cl
certutil -hashfile extern\dolphin\include\dolphin\types.h SHA256
certutil -hashfile src\sysdolphin\baselib\random.c SHA256
certutil -hashfile src\sysdolphin\baselib\archive.h SHA256
echo COMMAND: cl /nologo /std:c11 /Od /fp:strict /Isrc /Iextern\dolphin\include research\target-test\probes\windows_layout.c src\sysdolphin\baselib\random.c /Foresearch\target-test\local\windows-probe\ /Feresearch\target-test\local\windows-probe\windows_layout.exe
cl /nologo /std:c11 /Od /fp:strict /Isrc /Iextern\dolphin\include research\target-test\probes\windows_layout.c src\sysdolphin\baselib\random.c /Foresearch\target-test\local\windows-probe\ /Feresearch\target-test\local\windows-probe\windows_layout.exe
if errorlevel 1 exit /b 1
echo COMMAND: research\target-test\local\windows-probe\windows_layout.exe
research\target-test\local\windows-probe\windows_layout.exe
exit /b %errorlevel%

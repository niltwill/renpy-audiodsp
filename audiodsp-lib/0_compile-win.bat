:: Use common variables
if exist "build_config.bat" (
    call build_config.bat
) else (
    echo "build_config.bat is not found!"
    exit /b
)

:: Create output directory if it doesn't exist yet
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

:: We don't build it as a plugin by default (safety check)
if not defined PLUGIN_MODE set PLUGIN_MODE=0

:: Find Visual Studio X64 (as needed for Ren'Py)
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set VS_INSTALL=%%i
if not defined VS_INSTALL ( echo ERROR: Visual Studio not found. & pause & exit /b 1 )
call "%VS_INSTALL%\VC\Auxiliary\Build\vcvars64.bat" >nul

if %PLUGIN_MODE% == 0 (
    cl /O2 /LD %FLAGS% /I. "%SOURCES%" /Fe:"%OUT_DIR%\audiodsp_win64.dll"
) else (
    :: C11 needed for C atomics - but only if PV_ENABLE_THREAD_SAFE_RING is on (for DAW/plugin use only), otherwise keep this off (note: still experimental feature, use with care)
    echo "Building DAW/plugin mode..."
    cl /std:c11 /experimental:c11atomics /O2 /LD %PLUGIN_FLAGS% /I. "%SOURCES%" /Fe:"%OUT_DIR%\audiodsp_win64.dll"
)
if errorlevel 1 exit /b %errorlevel%

:: cleanup
if exist "audiodsp.obj" ( del /Q "audiodsp.obj" )
if exist "kiss_fft.obj" ( del /Q "kiss_fft.obj" )
if exist "kiss_fftr.obj" ( del /Q "kiss_fftr.obj" )
if exist "%OUT_DIR%\audiodsp_win64.exp" ( del /Q "%OUT_DIR%\audiodsp_win64.exp" )
if exist "%OUT_DIR%\audiodsp_win64.lib" ( del /Q "%OUT_DIR%\audiodsp_win64.lib" )

echo "Built: %OUT_DIR%\audiodsp_win64.dll"


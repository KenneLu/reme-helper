@echo off
rem ---------------------------------------------------------------------------
rem reme-helper local release build: tests -> icon -> PyInstaller -> verify
rem
rem ASCII-only on purpose: cmd.exe parses .bat with the machine ANSI code page,
rem so non-ASCII comments can be mis-read and break the script.
rem
rem Usage: scripts\build.bat [release] [norun] [nopause] [clean] [--force]
rem   release   pass --release to main.py so the tray startup path is verified
rem   norun     do not start the built exe (starting it is the default)
rem   nopause   unattended (no "press any key") - used by CI
rem   clean     remove the build cache; add --force to delete releases too
rem
rem Version comes from src\main.py VERSION (single source of truth).
rem ---------------------------------------------------------------------------
setlocal EnableExtensions
cd /d "%~dp0.."

rem Build and test instances must never share the resident tray data
rem root (config / log / quit.request). Pin it under build\ inside the
rem repository so cleanup is atomic and the running user environment is untouched.
set "REME_HELPER_DATA_DIR=%CD%\build\test-data"
set "DIY_TOOL_NO_DIALOG=1"

set RUN_AFTER=1
set NOPAUSE=
set CLEAN_ONLY=
set FORCE_CLEAN=
set RELEASE_FLAG=
set BUILD_ARGS=%*
if not defined BUILD_ARGS goto :args_done
for %%a in (%BUILD_ARGS%) do (
  if /i "%%a"=="release" set RELEASE_FLAG=--release
  if /i "%%a"=="norun" set RUN_AFTER=
  if /i "%%a"=="nopause" set NOPAUSE=1
  if /i "%%a"=="clean" set CLEAN_ONLY=1
  if /i "%%a"=="--force" set FORCE_CLEAN=1
)
:args_done

rem ---------------------------------------------------------------------------
rem IDENT line: record git revision, dirty status, and src\main.py SHA-256 up front.
rem Degrades cleanly when git or PowerShell is unavailable.
rem ---------------------------------------------------------------------------
set "IDENT_REV=(no git)"
for /f "usebackq delims=" %%r in (`git -C "%CD%" rev-parse --short HEAD 2^>nul`) do set "IDENT_REV=%%r"
set "IDENT_DIRTY=no"
for /f "usebackq delims=" %%s in (`git -C "%CD%" status --porcelain 2^>nul`) do set "IDENT_DIRTY=yes"
set "IDENT_SHA=?"
for /f "usebackq delims=" %%h in (`%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "(Get-FileHash -Algorithm SHA256 src\main.py).Hash" 2^>nul`) do set "IDENT_SHA=%%h"
echo [IDENT] rev=%IDENT_REV% dirty=%IDENT_DIRTY% src\main.py sha256=%IDENT_SHA%

rem Interpreter: honor PYTHON_EXE when set, otherwise probe PATH python and py -3.
set "PY=%PYTHON_EXE%"
if defined PY if not exist "%PY%" set "PY="
if not defined PY (
  python -c "import sys" >nul 2>nul && set "PY=python"
)
if not defined PY (
  for /f "usebackq delims=" %%p in (`py -3 -c "import sys; print(sys.executable)" 2^>nul`) do set "PY=%%p"
)
if not defined PY set "PY=python"
"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Set PYTHON_EXE or add python to PATH.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem Version: read from main.py so the script and the app cannot drift apart.
rem Robust parse: take everything after '=', drop quotes, then keep the FIRST
rem space-delimited token. A trailing comment on the VERSION line can therefore
rem never leak into the version string / release path (same fix in the template).
set VERSION=
for /f "tokens=2 delims==" %%a in ('%SystemRoot%\System32\findstr.exe /b /c:"VERSION = " src\main.py') do set VERSION=%%a
for /f "tokens=1" %%a in ("%VERSION:"=%") do set VERSION=%%a
if not defined VERSION (
  echo [ERROR] Cannot read VERSION from src\main.py.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
set PACKAGE=reme-helper-%VERSION%
rem Naming rule (2026-10-26): the EXE name and every folder the app / updater /
rem user sees are STABLE - no version number anywhere in the path. The version
rem lives in the exe's PE metadata (--version-file below) and in the release
rem ASSET name only (the download URL needs it). The versioned release build dir
rem is an internal build artifact; it is never shipped as a folder layout.
set APPNAME=reme-helper
set RELEASE_DIR=release\%PACKAGE%
set FROZEN_EXE=%RELEASE_DIR%\%APPNAME%.exe
set BUILD_CACHE=.cache
set STAGING=%BUILD_CACHE%\dist
set WRK=%BUILD_CACHE%\work
set SPEC=%BUILD_CACHE%\spec
set VENV=%BUILD_CACHE%\venv
rem Must be an absolute path: PyInstaller resolves --version-file relative to --specpath.
set VERSION_INFO=%CD%\%BUILD_CACHE%\version_info.txt

echo [VERSION] %VERSION%  release: %RELEASE_DIR%

if defined CLEAN_ONLY goto :clean

rem release-layout RELAXED (2026-09-19): target-dir existence is INFO, not a refusal.
rem Refusal is the running-instance guard below (build-run-detect); safety comes from exe-delete-guard - the
rem live instance holds its own exe (no FILE_SHARE_DELETE), so the kernel rejects
rem deleting it with winerror 32 rather than emptying it silently.
rem CLEANLINESS IS NOT RELAXED: the old dir is removed right after that guard, so
rem the build always assembles from scratch and never reuses a stale file.
if exist "%RELEASE_DIR%" (
  echo [INFO] %RELEASE_DIR% exists - will be removed and rebuilt from scratch.
)

rem ---------------------------------------------------------------------------
rem Running-instance guard (build-run-detect, refined 2026-09-19).
rem History: this gate used to refuse whenever ANY instance was running. Because
rem The same-version check (release dir already exists) is checked FIRST, that form's
rem only real effect was blocking harmless builds of OTHER versions. What is
rem actually unsafe is deleting/overwriting the directory a live instance runs
rem from - so the judgement is directory equality, not 'is an instance running'.
rem Since release-layout was relaxed (2026-09-19), THIS guard is the sole refusal: the block
rem branch below is no longer belt-and-braces, it is load-bearing.
rem The same guard must precede any manual rm/rmdir of a release dir.
rem ---------------------------------------------------------------------------
set "RUNNING_EXE="
for /f "usebackq delims=" %%p in (`%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "(Get-Process -Name %APPNAME% -ErrorAction SilentlyContinue).Path | Select-Object -First 1"`) do set "RUNNING_EXE=%%p"
set "RUNNING_DIR="
rem goto-based on purpose: with no %APPNAME%.exe running the probe above yields nothing,
rem and the one-liner form used here before -
rem   if defined RUNNING_DIR if "%RUNNING_DIR:~-1%"=="\" set "RUNNING_DIR=%RUNNING_DIR:~0,-1%"
rem - expands to garbage when the variable is UNDEFINED and cmd aborts the whole script
rem with "The syntax of the command is incorrect." before the tasklist fallback below
rem can run. That is the state on every clean machine and every CI runner, i.e. the
rem build could only ever work on a box where the tray was already up. %%~dpd keeps a
rem trailing backslash; "path\." + %%~f is the standard way to drop it without a
rem string comparison.
if not defined RUNNING_EXE goto :running_dir_ready
for %%d in ("%RUNNING_EXE%") do set "RUNNING_DIR=%%~dpd"
for %%d in ("%RUNNING_DIR%.") do set "RUNNING_DIR=%%~fd"
:running_dir_ready
set "TARGET_DIR="
for %%d in ("%CD%\%RELEASE_DIR%") do set "TARGET_DIR=%%~fd"
if defined RUNNING_DIR if /i "%RUNNING_DIR%"=="%TARGET_DIR%" (
  echo [ERROR] A %APPNAME% instance is running FROM %RELEASE_DIR%.
  echo [ERROR] Exit it from the tray before building that directory.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if defined RUNNING_DIR echo [INFO] %APPNAME% running from "%RUNNING_DIR%" - not the target dir, build continues.
if not defined RUNNING_EXE (
  %SystemRoot%\System32\tasklist.exe /fo csv 2>nul | %SystemRoot%\System32\findstr.exe /i /c:"%APPNAME%.exe" >nul
  if not errorlevel 1 echo [WARN] %APPNAME%.exe is running but its path could not be read; target dir not verified.
)

rem release-layout relaxed: remove the existing same-version dir NOW (after the guard) so the
rem assembly below starts from zero. A live instance would have been refused above;
rem any other lock makes rmdir fail loudly right here instead of silently reusing.
if exist "%RELEASE_DIR%" (
  echo [INFO] removing %RELEASE_DIR% - rebuild from scratch ...
  rmdir /s /q "%RELEASE_DIR%"
)
if exist "%RELEASE_DIR%" (
  echo [ERROR] could not remove %RELEASE_DIR% - it is locked, possibly by a live instance.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem ---------------------------------------------------------------------------
call :mktools
if errorlevel 1 (
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem ---------------------------------------------------------------------------
rem (temp-leak-regression half retired with conformance_check.py: the submodule
rem borrow now pins the shared modules, so the copy-drift/leak audit machine is gone.)
rem sync_check gate: the template repo only exists on dev machines (CI checks
rem out a single repo) - skipped there, local builds keep it ON.
rem Family rule: every build.bat must gate on template drift.
if not exist "..\my-diy-tool-template\sync_check.py" goto :sync_skip
echo [GATE] template sync check ...
"%PY%" ..\my-diy-tool-template\sync_check.py --roots reme-helper
if errorlevel 1 goto :sync_fail
goto :sync_done
:sync_skip
echo [SKIP] template sync check: my-diy-tool-template not present (CI single-repo checkout)
goto :sync_done
:sync_fail
echo [ERROR] template drift detected. See my-diy-tool-template/sync_check.py output above.
if not defined NOPAUSE pause
call :drop_data_dir
exit /b 1
:sync_done

rem Temp leak check self-verification runs first and rolls back its injected fixture
rem before saving the real test-run baseline.
"%PY%" tests\temp_gate_selfcheck.py
if errorlevel 1 (
  echo [ERROR] temp check self-verification failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
rem Temp-dir leak check: snapshot entries before tests and verify zero new entries after.
rem Failed tests route through :test_failed so the leak check still runs before exiting.
"%PY%" tests\temp_gate.py --save
if errorlevel 1 (
  echo [ERROR] temp baseline failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
echo [TEST] tests suite (glob tests\test_*.py) ...
rem Glob all tests\test_*.py so newly added suites are always executed automatically.
set "TEST_LOGS=log\tests"
set "TESTFAIL=0"
for %%t in (tests\test_*.py) do (
  "%PY%" "%%t"
  if errorlevel 1 (
    echo [ERROR] test failed: %%t
    set "TESTFAIL=1"
  )
)
if not "%TESTFAIL%"=="0" goto :test_failed

echo [TEST] local OTA acceptance (template ota_test) ...
"%PY%" src\template\ota_test\run_local_ota_test.py --app-id %APPNAME%
if errorlevel 1 (
  echo [ERROR] local OTA acceptance test failed.
  goto :test_failed
)

rem Verify temp-dir leak check against the pre-test baseline.
"%PY%" tests\temp_gate.py
if errorlevel 1 (
  echo [ERROR] temp-dir leak: scratch root gained NEW entries during the tests.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

if exist "%STAGING%" rmdir /s /q "%STAGING%"

echo [BUILD] icon ...
rem Generate separate state/tray and small-frame-optimised taskbar assets.
"%PY%" src\main.py --make-icon
if errorlevel 1 (
  echo [ERROR] icon generation failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem the i18n locale tables (locales/zh.json + en.json) must ship inside
rem the package - frozen i18n loads them from _internal\locales\.
echo [BUILD] version metadata (PE FileVersion/ProductVersion) ...
rem The version is IN THE EXE'S FILE PROPERTIES, not in its name / folder name.
"%PY%" src\template\build_release\version_file.py "%VERSION_INFO%" %VERSION% %APPNAME% KenneLu
if errorlevel 1 (
  echo [ERROR] version metadata generation failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

echo [BUILD] PyInstaller onedir noconsole ...
rem onedir (not onefile) keeps tray startup instant: onefile unpacks the whole
rem runtime into %TEMP% on every launch.
rem Size control: numpy and the PIL avif/webp decoders are unused here and cost
rem about 34MB (package was ~70.7MB, becomes ~34.5MB). stdlib test/debug modules
rem dropped as well.
"%PY%" -m PyInstaller --noconfirm --clean --onedir --noconsole ^
  --name %APPNAME% ^
  --version-file "%VERSION_INFO%" ^
  --icon "%CD%\reme-helper-taskbar.ico" ^
  --add-data "%CD%\reme-helper.ico;." ^
  --add-data "%CD%\reme-helper-taskbar.ico;." ^
  --add-data "%CD%\docs;docs" ^
  --add-data "%CD%\skills;skills" ^
  --add-data "%CD%\locales;locales" ^
  --add-data "%CD%\resources;resources" ^
  --exclude-module numpy ^
  --exclude-module numpy.core ^
  --exclude-module PIL._avif ^
  --exclude-module PIL._webp ^
  --exclude-module unittest ^
  --exclude-module doctest ^
  --exclude-module pydoc ^
  --exclude-module pdb ^
  --distpath "%STAGING%" ^
  --workpath "%WRK%" ^
  --paths src ^
  --specpath "%SPEC%" ^
  %CD%\src\main.py ^
  --collect-all psutil ^
  --collect-all tkinter ^
  --collect-all yaml ^
  --hidden-import pystray ^
  --hidden-import PIL.ImageDraw ^
  --hidden-import template.tunnel_kit ^
  --hidden-import template.tunnel_ui
if errorlevel 1 (
  echo [ERROR] PyInstaller failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

echo [PACK] assembling %RELEASE_DIR% ...
if not exist "%RELEASE_DIR%" mkdir "%RELEASE_DIR%"
%SystemRoot%\System32\Robocopy.exe "%STAGING%\%APPNAME%" "%RELEASE_DIR%" /E /R:1 /W:1 /NFL /NDL /NP >nul
if errorlevel 8 (
  echo [ERROR] Package copy failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
rem Both READMEs ship: README.md is the canonical English one and README.zh-CN.md is
rem what most users here open. Copying only the English one left the Chinese reader
rem with the English file (each links to the other at the top, so a missing sibling
rem is a dead end). The pair is intentional - see 1.1.2 in CHANGELOG.
copy /y README.md "%RELEASE_DIR%\README.md" >nul
copy /y README.zh-CN.md "%RELEASE_DIR%\README.zh-CN.md" >nul
if not exist "%RELEASE_DIR%\README.zh-CN.md" (
  echo [ERROR] README.zh-CN.md was not copied into %RELEASE_DIR%.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
copy /y LICENSE "%RELEASE_DIR%\LICENSE" >nul
copy /y CHANGELOG.md "%RELEASE_DIR%\CHANGELOG.md" >nul
if not exist "%RELEASE_DIR%\LICENSE" (
  echo [ERROR] LICENSE was not copied into %RELEASE_DIR%.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\CHANGELOG.md" (
  echo [ERROR] CHANGELOG.md was not copied into %RELEASE_DIR%.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
xcopy /e /i /y "docs" "%RELEASE_DIR%\docs" >nul
xcopy /e /i /y "skills" "%RELEASE_DIR%\skills" >nul
if errorlevel 1 (
  echo [ERROR] docs copy failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem A release ships a template config, never the developer's live config.json:
rem the live one holds the LLM/embedding keys and the user's own targets.
"%PY%" scripts\make_release_config.py "%RELEASE_DIR%\config.json"
if errorlevel 1 (
  echo [ERROR] make_release_config.py failed.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)

rem Deliverable checks: exe + integration doc + capture skills. The app looks in docs first and
rem then in _internal\docs, so both layouts remain covered.
if not exist "%FROZEN_EXE%" (
  echo [ERROR] %APPNAME%.exe missing from the release.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
rem Guard against a silently empty package: --name and the robocopy source must
rem stay in step. If they ever drift, robocopy copies nothing and still returns
rem below 8, so the zip would ship with the exe and no runtime at all.
if not exist "%RELEASE_DIR%\_internal\base_library.zip" (
  echo [ERROR] _internal has no runtime - the package is incomplete.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
rem Tcl/Tk runtime (template-original-eol). No smoke check can see this: nothing in smoke()
rem creates a Tk object, and Tcl is only read on the FIRST tkinter.Tk() - so a package
rem missing tcl can pass every gate and still die in the user's hands with
rem "Can't find a usable init.tcl". These three files are what the user saw missing
rem once the package had been damaged (a stray rm -rf took the whole _internal with
rem it), so the check exists to catch a damaged/incomplete package, not to fix a
rem packaging omission - all four tools ship them today.
if not exist "%RELEASE_DIR%\_internal\_tkinter.pyd" (
  echo [ERROR] Tk runtime missing: _internal\_tkinter.pyd
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\_internal\tcl86t.dll" (
  echo [ERROR] Tk runtime missing: _internal\tcl86t.dll
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\_internal\_tcl_data" (
  echo [ERROR] Tk runtime missing: _internal\_tcl_data
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\docs\zh\setup.md" (
  echo [ERROR] integration doc missing from the release.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\skills\capture\capture.mjs" (
  echo [ERROR] capture script missing from the release.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\skills\capture\capture_cc.mjs" (
  echo [ERROR] Claude Code capture script missing from the release.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\_internal\reme-helper-taskbar.ico" (
  echo [ERROR] taskbar icon asset missing from the release.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
if not exist "%RELEASE_DIR%\_internal\docs\en\setup.md" (
  echo [WARN] doc not found under _internal - the copy next to the exe still works.
)

rem Point every packaged check at the config that ships with THIS package, not at
rem whatever the developer's machine keeps in %LOCALAPPDATA%\reme-helper. Without
rem this the --release gate reads a live config and trips its own assertions
rem (llm empty / no personal targets / no autostart).
set "REME_HELPER_CONFIG=%RELEASE_DIR%\config.json"

echo [TEST] smoke test ...
"%FROZEN_EXE%" --smoke
if errorlevel 1 goto :smoke_failed
type "%RELEASE_DIR%\log\smoke.log"
echo.
echo [TEST] settings window build check ...
"%FROZEN_EXE%" --ui-check
if errorlevel 1 goto :ui_failed
type "%RELEASE_DIR%\log\ui-check.log"
echo.
echo [TEST] packaged icon generation - PIL inside the frozen build ...
rem after excluding numpy and the avif/webp decoders, prove the tray icon still
rem renders in the packaged environment
"%FROZEN_EXE%" --make-icon >nul
if errorlevel 1 (
  echo [ERROR] Packaged icon generation failed - a PIL dependency was excluded.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
rem Remove duplicate icon artifacts dropped into %RELEASE_DIR% root by the frozen --make-icon check
rem (canonical icon assets already reside under %RELEASE_DIR%\_internal\).
if exist "%RELEASE_DIR%\%APPNAME%.ico" del /q "%RELEASE_DIR%\%APPNAME%.ico"
if exist "%RELEASE_DIR%\%APPNAME%-taskbar.ico" del /q "%RELEASE_DIR%\%APPNAME%-taskbar.ico"
if exist "%RELEASE_DIR%\resources\icons" rmdir /s /q "%RELEASE_DIR%\resources\icons"
if exist "%RELEASE_DIR%\resources" rmdir "%RELEASE_DIR%\resources" 2>nul
echo.

rem The release gate: goto-based on purpose. Nested if-blocks plus errorlevel
rem checks inside them are parsed unreliably by cmd (a stray "(" in an echo or a
rem nested failure can silently skip the exit), and this gate must never be
rem skipped - it is what keeps a broken package from being published.
if not defined RELEASE_FLAG goto :release_done
echo [TEST] tray startup path, --release ...
"%FROZEN_EXE%" --release
if errorlevel 1 goto :release_failed
type "%RELEASE_DIR%\log\release.log"
echo.

:release_done

rem Diagnostics are never part of a release. This runs as the LAST thing before
rem launch on purpose: each check below starts the frozen exe, which recreates
rem log/ while writing its own diagnostics, so cleaning earlier leaves an empty
rem log/ in the shipped folder (defeats the point of shipping none).
if exist "%RELEASE_DIR%\log" rmdir /s /q "%RELEASE_DIR%\log"
for %%f in (smoke.log ui-check.log release.log i18n_review.md lang-audit.log) do if exist "%%f" del /q "%%f"
if exist "log\tests" rmdir /s /q "log\tests"
if exist "%RELEASE_DIR%\log" (
  echo [WARN] %RELEASE_DIR%\log came back while packaging - check for a stray writer.
)

call :drop_data_dir
if defined DROP_DATA_FAILED (
  echo [ERROR] Isolated build test directories could not be removed.
  if not defined NOPAUSE pause
  exit /b 1
)

echo [DONE] release: %FROZEN_EXE%
rem Clear test isolation overrides before launching the built exe so the launched
rem app uses the normal user data directory rather than build\test-data or release\config.json.
set "REME_HELPER_CONFIG="
set "REME_HELPER_DATA_DIR="
set "DIY_TOOL_NO_DIALOG="
if defined RUN_AFTER (
  echo [RUN] starting %APPNAME%.exe ...
  start "" "%FROZEN_EXE%"
)
if not defined NOPAUSE pause
exit /b 0

rem ---------------------------------------------------------------------------
rem test_failed: run the temp-dir leak check even on test failure, then clean up and fail.
rem ---------------------------------------------------------------------------
:test_failed
set "TESTFAIL=1"
"%PY%" tests\temp_gate.py
if errorlevel 1 set "TESTFAIL=1"
if not defined NOPAUSE pause
call :drop_data_dir
exit /b 1

rem ---------------------------------------------------------------------------
rem drop_data_dir: remove only the isolated data directory created by this script.
rem ---------------------------------------------------------------------------
:drop_data_dir
set "DROP_DATA_FAILED="
set "BUILD_TEST_DATA=%CD%\build\test-data"
if not exist "%BUILD_TEST_DATA%" goto :drop_data_dir_parent
rmdir /s /q "%BUILD_TEST_DATA%" 2>nul
if not exist "%BUILD_TEST_DATA%" goto :drop_data_dir_parent
echo [WARN] %BUILD_TEST_DATA% survived the delete - open handle or live instance.
set "DROP_DATA_FAILED=1"
:drop_data_dir_parent
if exist "%CD%\build" rmdir "%CD%\build" 2>nul
goto :eof

rem ---------------------------------------------------------------------------
rem release_failed: the packaged self-check said no; never publish this build
rem ---------------------------------------------------------------------------
:release_failed
echo [ERROR] --release check failed. See %RELEASE_DIR%\log\release.log
if exist "%RELEASE_DIR%\log\release.log" type "%RELEASE_DIR%\log\release.log"
if not defined NOPAUSE pause
call :drop_data_dir
exit /b 1

rem ---------------------------------------------------------------------------
rem smoke_failed / ui_failed: same shape as release_failed, and for the same
rem reason. The diagnostic log lives in %RELEASE_DIR%\log, which exists only on
rem the machine that ran the build - on CI it is destroyed with the runner. A
rem failure that says "see smoke.log" and then prints nothing is a failure
rem nobody can act on: the first v1.0.7 release died on exactly that.
rem ---------------------------------------------------------------------------
:smoke_failed
echo [ERROR] Smoke test failed. See %RELEASE_DIR%\log\smoke.log
if exist "%RELEASE_DIR%\log\smoke.log" type "%RELEASE_DIR%\log\smoke.log"
if not defined NOPAUSE pause
call :drop_data_dir
exit /b 1

:ui_failed
echo [ERROR] UI check failed. See %RELEASE_DIR%\log\ui-check.log
if exist "%RELEASE_DIR%\log\ui-check.log" type "%RELEASE_DIR%\log\ui-check.log"
if not defined NOPAUSE pause
call :drop_data_dir
exit /b 1

rem ---------------------------------------------------------------------------
rem clean
rem ---------------------------------------------------------------------------
:clean
if exist "%BUILD_CACHE%" rmdir /s /q "%BUILD_CACHE%"
echo [CLEAN] removed %BUILD_CACHE%
if not defined FORCE_CLEAN (
  echo [CLEAN] kept release - add --force to delete built releases too
  goto :clean_logs
)
set "CLEAN_RUNNING_EXE="
for /f "usebackq delims=" %%p in (`%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "(Get-Process -Name %APPNAME% -ErrorAction SilentlyContinue).Path | Select-Object -First 1"`) do set "CLEAN_RUNNING_EXE=%%p"
if not defined CLEAN_RUNNING_EXE goto :clean_release_ok
echo "%CLEAN_RUNNING_EXE%" | %SystemRoot%\System32\findstr.exe /i /c:"%CD%\release\" >nul
if not errorlevel 1 (
  echo [ERROR] A %APPNAME% instance is running from release\ - exit it before running clean --force.
  if not defined NOPAUSE pause
  call :drop_data_dir
  exit /b 1
)
:clean_release_ok
if exist release rmdir /s /q release
echo [CLEAN] removed release
:clean_logs
for %%f in (smoke.log ui-check.log release.log i18n_review.md lang-audit.log) do if exist %%f del /q %%f
call :drop_data_dir
if not defined NOPAUSE pause
exit /b 0

rem ---------------------------------------------------------------------------
rem mktools: PyInstaller must be runnable; install it into an isolated venv when
rem the interpreter does not have it, so a clean machine (CI) just works.
rem ---------------------------------------------------------------------------
:mktools
"%PY%" -c "import PyInstaller" >nul 2>nul
if not errorlevel 1 exit /b 0
if exist "%VENV%\Scripts\python.exe" goto :mktools_use

echo [SETUP] PyInstaller missing - creating %VENV% ...
"%PY%" -m venv "%VENV%"
if errorlevel 1 (
  echo [ERROR] Could not create the build venv.
  call :drop_data_dir
  exit /b 1
)

:mktools_use
echo [SETUP] installing build requirements ...
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet --upgrade pip
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet -r requirements.txt
"%VENV%\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet pyinstaller
if errorlevel 1 (
  echo [ERROR] pip install failed.
  call :drop_data_dir
  exit /b 1
)
echo [SETUP] using %VENV%\Scripts\python.exe for this build
set PY=%VENV%\Scripts\python.exe
exit /b 0

@echo off
chcp 65001 >nul
echo ================================================================
echo  ADB Tool 打包脚本（单文件版）
echo ================================================================
REM 产出**唯一**的运行文件：dist\ADBTool.exe（双击即用，无需其它文件）
REM
REM 之前有三个打包脚本（package.bat 目录版 / package_onefile.bat 单文件版 /
REM package.ps1 目录版 PowerShell），产物分散在 dist\ADBTool\ 和 dist\ 根下，
REM 导致「不知道该运行哪个」—— 现在统一成这一个。
REM
REM 需要目录版（启动快 12 秒，但必须连 _internal 一起拷）时手动执行：
REM     python -m PyInstaller ADBTool_onedir.spec --noconfirm --clean
REM 需要打包自检版时：
REM     python -m PyInstaller ADBTool_selftest.spec --noconfirm --clean

set "PYTHON=D:\tool\python\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

echo Using Python: %PYTHON%
echo.
echo Cleaning old build files...
if exist build rmdir /s /q build
if exist build_onedir rmdir /s /q build_onedir
if exist dist_onedir rmdir /s /q dist_onedir
if exist dist\ADBTool rmdir /s /q dist\ADBTool
if exist dist\ADBTool_selftest rmdir /s /q dist\ADBTool_selftest

echo.
echo Executing packaging (ADBTool.spec)...
"%PYTHON%" -m PyInstaller ADBTool.spec --noconfirm --clean

echo.
echo ================================================================
echo  Packaging completed!
echo  RUN THIS:  dist\ADBTool.exe
echo  (single file - just double-click it)
echo ================================================================

echo.
echo Press any key to open dist folder...
pause >nul
explorer dist

# Build portable Windows executables (GUI + CLI) and ZIP package (v1.5.1)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

foreach ($d in @("build", "dist", "release")) {
    if (Test-Path $d) { Remove-Item -Recurse -Force $d }
}

if (-not (Test-Path "assets\black_tomato.ico")) {
    Write-Output "=== Generating Black Tomato icon assets ==="
    & python scripts\make_icon.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$CommonExcludes = @(
    "--exclude-module", "PySide6", "--exclude-module", "tkinter",
    "--exclude-module", "matplotlib", "--exclude-module", "numpy",
    "--exclude-module", "pandas", "--exclude-module", "scipy",
    "--exclude-module", "IPython", "--exclude-module", "notebook",
    "--exclude-module", "zmq", "--exclude-module", "PIL",
    "--exclude-module", "rich", "--exclude-module", "pygments",
    "--exclude-module", "traitlets", "--exclude-module", "cryptography",
    "--exclude-module", "bcrypt", "--exclude-module", "setuptools",
    "--exclude-module", "pkg_resources", "--exclude-module", "wheel",
    "--exclude-module", "pytest", "--exclude-module", "lxml",
    "--exclude-module", "sqlalchemy", "--exclude-module", "tornado",
    "--exclude-module", "jinja2", "--exclude-module", "yaml",
    "--exclude-module", "aiohttp", "--exclude-module", "requests"
)
$WinHidden = @(
    "--hidden-import", "win32crypt",
    "--hidden-import", "win32api",
    "--hidden-import", "win32con",
    "--hidden-import", "win32process",
    "--hidden-import", "win32gui"
)

Write-Output "=== Building GUI: v2rayN-Gemini-Checker.exe ==="
$GuiArgs = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
    "--name", "v2rayN-Gemini-Checker",
    "--icon", "assets\black_tomato.ico",
    "--add-data", "assets;assets",
    "--exclude-module", "PyQt6.QtWebEngineCore",
    "--exclude-module", "PyQt6.QtWebEngineWidgets",
    "--exclude-module", "PyQt6.QtMultimedia",
    "--exclude-module", "PyQt6.QtQml",
    "--exclude-module", "PyQt6.QtQuick",
    "--exclude-module", "PyQt6.QtOpenGL",
    "--exclude-module", "PyQt6.QtDesigner"
) + $CommonExcludes + $WinHidden + @("app.py")
& python @GuiArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Output "=== Building CLI: v2rayN-Gemini-CLI.exe ==="
$CliArgs = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--console", "--onefile",
    "--name", "v2rayN-Gemini-CLI",
    "--icon", "assets\black_tomato.ico",
    "--exclude-module", "PyQt6"
) + $CommonExcludes + $WinHidden + @("cli.py")
& python @CliArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$PortableDir = Join-Path $ProjectRoot "release\v2rayN-Gemini-Checker-Portable"
New-Item -ItemType Directory -Path $PortableDir -Force | Out-Null
Copy-Item -Path "dist\v2rayN-Gemini-Checker\*" -Destination $PortableDir -Recurse -Force
Copy-Item -Path "dist\v2rayN-Gemini-CLI.exe" -Destination $PortableDir -Force
Copy-Item -Path "assets" -Destination (Join-Path $PortableDir "assets") -Recurse -Force
Set-Content -Path (Join-Path $PortableDir "portable.flag") -Value "portable=true" -Encoding UTF8
Copy-Item -Path "README.md" -Destination (Join-Path $PortableDir "README.md") -Force

$ZipPath = Join-Path $ProjectRoot "release\v2rayN-Gemini-Checker-Portable-win64.zip"
Compress-Archive -Path $PortableDir -DestinationPath $ZipPath -CompressionLevel Optimal -Force
Write-Output "Build complete: $ZipPath"

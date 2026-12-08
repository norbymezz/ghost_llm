param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

function Find-FirstExistingFile {
    param([string[]]$Candidates)

    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    return $null
}

function Find-FirstExistingDirectory {
    param([string[]]$Candidates)

    foreach ($candidate in $Candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Container)) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    return $null
}

Push-Location $Root

try {
    Write-Host "`n=== GhostLLM: build ===" -ForegroundColor Cyan

    # Python y dependencias.
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "No se encontró Python. Activá el entorno virtual."
    }

    & python -m pip check
    if ($LASTEXITCODE -ne 0) {
        throw "Hay dependencias Python incompatibles."
    }

    & python -m PyInstaller --version
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller no está instalado. Ejecutá: python -m pip install -r requirements-dev.txt"
    }

    # Tesseract.
    $tesseractDir = $env:GHOSTLLM_TESSERACT_DIR

    if (-not $tesseractDir) {
        $tesseractDir = Find-FirstExistingDirectory @(
            "$env:ProgramFiles\Tesseract-OCR",
            "${env:ProgramFiles(x86)}\Tesseract-OCR"
        )
    }

    if (-not $tesseractDir -or
        -not (Test-Path (Join-Path $tesseractDir "tesseract.exe"))) {
        throw "No se encontró Tesseract. Configurá GHOSTLLM_TESSERACT_DIR."
    }

    Write-Host "Tesseract: $tesseractDir"

    # Validar archivos necesarios para cualquier distribución.
    $requiredFiles = @(
        ".\GhostLLM.spec",
        ".\assets\GhostLLM.ico",
        ".\overlay-prototype\native\build.ps1"
    )

    foreach ($file in $requiredFiles) {
        if (-not (Test-Path $file -PathType Leaf)) {
            throw "Falta un archivo requerido: $file"
        }
    }

    # Dependencias exclusivas de la generación del instalador.
    if (-not $SkipInstaller) {
        if (-not (Test-Path ".\GhostLLM.iss" -PathType Leaf)) {
            throw "Falta un archivo requerido: .\GhostLLM.iss"
        }

        # Redistribuible de Visual C++.
        $vcRedist = Find-FirstExistingFile @(
            $env:GHOSTLLM_VCREDIST,
            "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\VC\Redist\MSVC\v143\vc_redist.x64.exe",
            "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\Community\VC\Redist\MSVC\v143\vc_redist.x64.exe"
        )

        if (-not $vcRedist) {
            $redistRoots = @(
                "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\VC\Redist\MSVC",
                "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\Community\VC\Redist\MSVC"
            )

            foreach ($directory in $redistRoots) {
                if (Test-Path $directory) {
                    $vcRedist = Get-ChildItem $directory -Filter vc_redist.x64.exe -Recurse |
                        Select-Object -First 1 -ExpandProperty FullName
                    if ($vcRedist) { break }
                }
            }
        }

        if (-not $vcRedist) {
            throw "No se encontró vc_redist.x64.exe. Configurá GHOSTLLM_VCREDIST."
        }

        Write-Host "VC++ Redistributable: $vcRedist"

        # Inno Setup.
        $iscc = Find-FirstExistingFile @(
            $env:INNO_SETUP_COMPILER,
            (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source,
            "D:\Inno Setup 7\ISCC.exe",
            "$env:ProgramFiles\Inno Setup 7\ISCC.exe",
            "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe"
        )

        if (-not $iscc) {
            throw "No se encontró ISCC.exe. Instalá Inno Setup 7 o configurá INNO_SETUP_COMPILER."
        }

        Write-Host "Inno Setup: $iscc"
    }

    # Compilar DLL nativa.
    Write-Host "`n=== Compilación nativa ===" -ForegroundColor Cyan
    & ".\overlay-prototype\native\build.ps1"

    $dll = ".\overlay-prototype\native\build\Release\overlay.dll"
    if (-not (Test-Path $dll -PathType Leaf)) {
        throw "No se generó overlay.dll."
    }

    # Generar distribución Python.
    Write-Host "`n=== PyInstaller ===" -ForegroundColor Cyan

    $previousTesseractDir = $env:GHOSTLLM_TESSERACT_DIR
    $env:GHOSTLLM_TESSERACT_DIR = $tesseractDir

    try {
        & python -m PyInstaller --clean --noconfirm ".\GhostLLM.spec"
        if ($LASTEXITCODE -ne 0) {
            throw "Falló PyInstaller."
        }
    }
    finally {
        $env:GHOSTLLM_TESSERACT_DIR = $previousTesseractDir
    }

    if (-not (Test-Path ".\dist\GhostLLM\GhostLLM.exe")) {
        throw "No se encontró el ejecutable generado por PyInstaller."
    }

    if ($SkipInstaller) {
        Write-Host "`nDistribución generada. Se omitió Inno Setup." -ForegroundColor Green
        return
    }

    # Crear instalador.
    Write-Host "`n=== Inno Setup ===" -ForegroundColor Cyan

    & $iscc "/DVCREDIST=$vcRedist" ".\GhostLLM.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la generación del instalador."
    }

    Write-Host "`nBuild e instalador completados." -ForegroundColor Green
}
finally {
    Pop-Location
}
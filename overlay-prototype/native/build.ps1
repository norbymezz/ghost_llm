$ErrorActionPreference = "Stop"

$nativeDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildDir = Join-Path $nativeDir "build"

# Buscar CMake en PATH.
$cmake = Get-Command cmake -ErrorAction SilentlyContinue

# Si no está en PATH, buscarlo en Visual Studio Build Tools.
if (-not $cmake) {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe",
        "$env:ProgramFiles\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
    )

    $cmakePath = $candidates |
        Where-Object { Test-Path $_ } |
        Select-Object -First 1

    if (-not $cmakePath) {
        throw "No se encontró CMake. Instalá CMake o agregalo al PATH."
    }

    $cmakeExe = $cmakePath
} else {
    $cmakeExe = $cmake.Source
}

Write-Host "CMake: $cmakeExe"

& $cmakeExe -S $nativeDir -B $buildDir -A x64
if ($LASTEXITCODE -ne 0) {
    throw "Falló la configuración de CMake."
}

& $cmakeExe --build $buildDir --config Release
if ($LASTEXITCODE -ne 0) {
    throw "Falló la compilación nativa."
}

Write-Host "Compilación nativa completada."

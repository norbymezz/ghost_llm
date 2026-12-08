# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path

ROOT = Path(SPECPATH)

TESSERACT_DIR = Path(
    os.environ.get(
        "GHOSTLLM_TESSERACT_DIR",
        r"C:\Program Files\Tesseract-OCR"
    )
)

if not TESSERACT_DIR.is_dir():
    raise FileNotFoundError(
        f"No se encontró el directorio de Tesseract: {TESSERACT_DIR}"
    )

a = Analysis(
    [str(ROOT / 'overlay-prototype/orchestrator/run_pipeline.py')],
    pathex=[str(ROOT / 'overlay-prototype')],
    binaries=[(
        str(ROOT / 'overlay-prototype/native/build/Release/overlay.dll'),
        'native/build/Release'
    )],
    datas=[(str(TESSERACT_DIR), 'Tesseract-OCR')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GhostLLM',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    icon=str(ROOT / 'assets/GhostLLM.ico'),
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GhostLLM',
)

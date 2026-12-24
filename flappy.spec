# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the one-file Windows exe.

Build (from the repo root, into the project venv):

    .\\.venv\\Scripts\\python.exe -m PyInstaller flappy.spec --noconfirm

Output: ``dist\\FlappyBird.exe`` (windowed / noconsole, self-contained).

The game generates every sprite and sound at runtime, so there are no data
files to bundle.  ``numpy`` is imported inside a try/except in
``flappy/audio.py``; the graph scanner misses it, so it is listed as a hidden
import.  Exclusions are conservative: only stdlib / optional-dependency
packages that pygame or numpy never import at runtime.
"""

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=["numpy"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "test", "unittest", "pydoc", "doctest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="FlappyBird",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

block_cipher = None

datas = [
    ("assets", "assets"),
]
binaries = []
hiddenimports = [
    "pymorphy3",
    "pymorphy3_dicts_ru",
    "win32com.client",
    "pythoncom",
    "PySide6.QtPdf",
]

for package in ("pymorphy3_dicts_ru", "docx", "playwright", "qtawesome"):
    collected = collect_all(package)
    datas += collected[0]
    binaries += collected[1]
    hiddenimports += collected[2]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PyQt5", "PyQt6",
        "matplotlib", "scipy", "pandas", "tkinter", "_tkinter",
        "torch", "torchvision", "torchaudio", "tensorflow", "tensorboard",
        "IPython", "jedi", "pytest", "unittest",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ArbitrumFSSP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="assets/app_icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ArbitrumFSSPApp",
)

# -*- mode: python ; coding: utf-8 -*-
"""
Cross-platform PyInstaller spec for Handwriting Studio V2.1
Supports Windows (--onedir portable) and macOS (.app bundle).
Explicitly excludes personal handwriting data (glyph_bank, glyph_metrics.json,
ink_profile.json, filled_template.pdf, references, patches, config, output, jobs).
"""

import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT_DIR = os.path.abspath(SPECPATH)
IS_WIN = sys.platform == 'win32'
IS_MAC = sys.platform == 'darwin'

datas = [
    ('ui.html', '.'),
    ('samples/ai_homework_demo.md', 'samples'),
]

for asset_name in ('app_icon.ico', 'app_icon.png', 'app_icon.icns'):
    asset_rel = os.path.join('assets', asset_name)
    if os.path.exists(os.path.join(ROOT_DIR, asset_rel)):
        datas.append((asset_rel, 'assets'))

for tpl_name in ('sampling_template.pdf', 'patch_template.pdf', 'template_layout.json'):
    if os.path.exists(os.path.join(ROOT_DIR, tpl_name)):
        datas.append((tpl_name, 'templates'))

datas += collect_data_files('webview')

binaries = []
binaries += collect_dynamic_libs('webview')

hiddenimports = [
    'runtime_paths',
    'extract_glyphs',
    'generate_template',
    'webview',
    'webview.http',
    'bottle',
    'proxy_tools',
    'pymupdf',
    'fitz',
    'PIL',
    'PIL.Image',
    'PIL.ImageDraw',
    'PIL.ImageFont',
    'PIL.ImageFilter',
    'numpy',
    'scipy',
    'scipy.ndimage',
    'scipy.special',
]
hiddenimports += collect_submodules('engine')

if IS_WIN:
    _win_cfg = os.path.join(ROOT_DIR, 'assets', 'HandwritingStudio.exe.config')
    if os.path.exists(_win_cfg):
        datas.append(('assets/HandwritingStudio.exe.config', '.'))
    datas += collect_data_files('clr_loader')
    datas += collect_data_files('pythonnet')
    binaries += collect_dynamic_libs('clr_loader')
    binaries += collect_dynamic_libs('pythonnet')
    hiddenimports += [
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
        'webview.platforms.mshtml',
        'clr',
        'clr_loader',
        'pythonnet',
        'cffi',
        'pycparser',
    ]
    hiddenimports += collect_submodules('clr_loader')
    hiddenimports += collect_submodules('pythonnet')
elif IS_MAC:
    hiddenimports += [
        'webview.platforms.cocoa',
        'objc',
        'Foundation',
        'AppKit',
        'WebKit',
        'Quartz',
        'UniformTypeIdentifiers',
        'PyObjCTools',
        'PyObjCTools.AppHelper',
    ]

excludes = [
    'PySide6',
    'shiboken6',
    'PyQt5',
    'PyQt6',
    'qtpy',
    'PySide2',
    'tkinter',
    '_tkinter',
    'matplotlib',
    'IPython',
    'jupyter',
    'pytest',
    'pymupdf_layout',
    'pymupdf4llm',
    'onnxruntime',
    'networkx',
    'yaml',
    'protobuf',
    'google.protobuf',
    'flatbuffers',
    'tabulate',
    'gui',
    'app',
    'tests',
    'jobs',
    'create_desktop_shortcut',
    'render_markdown',
]

win_icon = os.path.join(ROOT_DIR, 'assets', 'app_icon.ico')
icns_icon = os.path.join(ROOT_DIR, 'assets', 'app_icon.icns')
png_icon = os.path.join(ROOT_DIR, 'assets', 'app_icon.png')
mac_icon = icns_icon if os.path.exists(icns_icon) else png_icon
exe_icon = win_icon if IS_WIN else mac_icon

a = Analysis(
    ['app_glass.py'],
    pathex=[ROOT_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='HandwritingStudio',
    debug=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=exe_icon if os.path.exists(exe_icon) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='HandwritingStudio',
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name='Handwriting Studio.app',
        icon=mac_icon if os.path.exists(mac_icon) else None,
        bundle_identifier='com.handwritingstudio.app',
        info_plist={
            'CFBundleName': 'Handwriting Studio',
            'CFBundleDisplayName': 'Handwriting Studio',
            'CFBundleShortVersionString': '2.4.1',
            'CFBundleVersion': '2.4.1',
            'NSHighResolutionCapable': True,
            'NSRequiresAquaSystemAppearance': False,
            'NSAppTransportSecurity': {'NSAllowsArbitraryLoads': True},
        },
    )

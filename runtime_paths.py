"""
Runtime path helpers for Handwriting Studio.

Separates read-only bundled assets (`get_resource_path`, supporting dev and PyInstaller
`sys._MEIPASS`) from persistent writable user data (`get_user_data_path`):
- Windows frozen: portable `<exe_dir>/user_data` if `portable.flag` exists beside
  the executable, else `%APPDATA%/HandwritingStudio`.
- macOS frozen: `~/Library/Application Support/HandwritingStudio`.
- Linux/POSIX frozen: `$XDG_DATA_HOME/HandwritingStudio` (or `~/.local/share/HandwritingStudio`).
"""

from __future__ import annotations

import os
import sys
from typing import Dict, Tuple

APP_NAME = 'HandwritingStudio'
_USER_DATA_CACHE: Dict[Tuple[str, str, str], str] = {}


def is_frozen() -> bool:
    """Return True when running inside a frozen executable (PyInstaller)."""
    return bool(getattr(sys, 'frozen', False))


def get_bundle_root() -> str:
    """Return the root directory containing read-only bundled application resources."""
    if is_frozen():
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            return os.path.abspath(str(meipass))
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_path(*parts: str) -> str:
    """Resolve a read-only bundled resource path inside the dev repo or frozen bundle."""
    return os.path.join(get_bundle_root(), *parts)


def _is_dir_writable(path: str) -> bool:
    """Return True if `path` can be created and written to cleanly."""
    probe = os.path.join(path, '.write_probe')
    try:
        os.makedirs(path, exist_ok=True)
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
        os.remove(probe)
        return True
    except OSError:
        return False


def get_user_data_root(app_name: str = APP_NAME, *, _force_recompute: bool = False) -> str:
    """
    Resolve the persistent writable user data directory.

    - Development mode: repository root when writable; otherwise XDG data dir.
    - Frozen macOS (`darwin`): `~/Library/Application Support/<app_name>`.
    - Frozen Windows (`win32`): `<exe_dir>/user_data` if `portable.flag` exists beside
      the executable (portable mode), otherwise `%APPDATA%/<app_name>`.
    - Frozen Linux / POSIX: `$XDG_DATA_HOME/<app_name>` or `~/.local/share/<app_name>`.
    """
    if not is_frozen():
        dev_root = os.path.dirname(os.path.abspath(__file__))
        installed = os.path.exists(os.path.join(dev_root, '.installed'))
        if not installed and _is_dir_writable(dev_root):
            return dev_root
        # Installed copy (marker or read-only /opt): fall through to XDG.

    cache_key = (sys.platform, os.path.abspath(sys.executable), app_name)
    if not _force_recompute and cache_key in _USER_DATA_CACHE:
        return _USER_DATA_CACHE[cache_key]

    if sys.platform == 'darwin':
        support_base = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support')
        resolved = os.path.abspath(os.path.join(support_base, app_name))
        os.makedirs(resolved, exist_ok=True)
    elif sys.platform == 'win32':
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        portable_flag = os.path.join(exe_dir, 'portable.flag')
        if os.path.exists(portable_flag):
            resolved = os.path.abspath(os.path.join(exe_dir, 'user_data'))
            os.makedirs(resolved, exist_ok=True)
        else:
            appdata_base = os.environ.get('APPDATA') or os.path.expanduser('~')
            resolved = os.path.abspath(os.path.join(appdata_base, app_name))
            os.makedirs(resolved, exist_ok=True)
    else:
        xdg_base = os.environ.get('XDG_DATA_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'share')
        resolved = os.path.abspath(os.path.join(xdg_base, app_name))
        os.makedirs(resolved, exist_ok=True)

    _USER_DATA_CACHE[cache_key] = resolved
    return resolved


def get_user_data_path(*parts: str) -> str:
    """Resolve a path inside the persistent writable user data directory."""
    return os.path.join(get_user_data_root(), *parts)


def ensure_user_data_dirs() -> str:
    """Ensure required writable subdirectories exist and return the user data root."""
    root = get_user_data_root()
    for rel in (
        'glyph_bank',
        'config',
        'output',
        os.path.join('output', '_gui_preview'),
        'patches',
        'templates',
    ):
        os.makedirs(os.path.join(root, rel), exist_ok=True)
    return root

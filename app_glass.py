"""
Apple Liquid Glass (pywebview: Edge WebView2 on Windows, Cocoa WKWebView on macOS)
desktop entry point for Handwriting Studio.
Automatically bootstraps into the project `.venv` if launched with system Python.
"""

from __future__ import annotations

import base64
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

if not getattr(sys, 'frozen', False):
    _dev_root = os.path.abspath(os.path.dirname(__file__))
    if _dev_root not in sys.path:
        sys.path.insert(0, _dev_root)
    try:
        import pymupdf  # noqa: F401
        import webview  # noqa: F401
    except ImportError:
        if sys.platform == 'win32':
            venv_dir = os.path.join(_dev_root, '.venv', 'Scripts')
            is_windowless = os.path.basename(sys.executable).lower() == 'pythonw.exe'
            cands = [
                os.path.join(venv_dir, 'pythonw.exe' if is_windowless else 'python.exe'),
                os.path.join(venv_dir, 'python.exe'),
            ]
        else:
            venv_dir = os.path.join(_dev_root, '.venv', 'bin')
            cands = [
                os.path.join(venv_dir, 'python3'),
                os.path.join(venv_dir, 'python'),
            ]
        cur_exe = os.path.abspath(sys.executable)
        cand = next((p for p in cands if os.path.exists(p) and os.path.abspath(p) != cur_exe), '')
        if cand:
            raise SystemExit(subprocess.call([cand, os.path.abspath(__file__), *sys.argv[1:]]))
        raise

from runtime_paths import (
    ensure_user_data_dirs,
    get_bundle_root,
    get_resource_path,
    get_user_data_path,
    get_user_data_root,
)

PROJECT_ROOT = get_bundle_root()

if sys.platform == 'win32' and not os.environ.get('PYTHONNET_NETFX_CONFIG_FILE'):
    for _cfg_cand in (
        os.path.join(os.path.dirname(os.path.abspath(sys.executable)), 'HandwritingStudio.exe.config'),
        get_resource_path('HandwritingStudio.exe.config'),
        get_resource_path('assets', 'HandwritingStudio.exe.config'),
    ):
        if os.path.exists(_cfg_cand):
            os.environ['PYTHONNET_NETFX_CONFIG_FILE'] = os.path.abspath(_cfg_cand)
            break

import pymupdf
import webview

from engine import (
    RenderOptions,
    RenderStats,
    analyze_markdown,
    generate_custom_patch_template,
    import_filled_patch,
    list_glyph_bank_summary,
    render_markdown_to_pdf,
)

CF_UNICODETEXT = 13


def _read_windows_clipboard() -> str:
    """Read plain Unicode text from the Windows clipboard without extra dependencies."""
    if sys.platform != 'win32':
        return ''
    import ctypes
    import ctypes.wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ctypes.wintypes.HWND]
    user32.OpenClipboard.restype = ctypes.wintypes.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.wintypes.BOOL
    user32.GetClipboardData.argtypes = [ctypes.wintypes.UINT]
    user32.GetClipboardData.restype = ctypes.c_void_p

    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.wintypes.BOOL

    if not user32.OpenClipboard(None):
        return ''
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ''
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ''
        try:
            return ctypes.wstring_at(ptr) or ''
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ''
    finally:
        user32.CloseClipboard()


def _read_clipboard_gtk() -> str:
    """Read the clipboard via GTK; works on X11 and Wayland without CLI tools."""
    try:
        import gi

        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, GLib, Gtk

        result = {'text': ''}
        done = threading.Event()

        def _on_text(_clipboard, text, _data) -> None:
            result['text'] = text or ''
            done.set()

        def _request() -> bool:
            try:
                clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
                clipboard.request_text(_on_text, None)
            except Exception:
                done.set()
            return False

        GLib.idle_add(_request)
        done.wait(timeout=1.5)
        return result['text']
    except Exception:
        return ''


def _read_clipboard() -> str:
    """Read plain Unicode text from the OS clipboard across Windows, macOS, and POSIX."""
    if sys.platform == 'win32':
        return _read_windows_clipboard()
    if sys.platform == 'darwin':
        try:
            proc = subprocess.run(
                ['pbpaste'],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=3,
                env={**os.environ, 'LANG': 'en_US.UTF-8'},
            )
            return proc.stdout if proc.returncode == 0 else ''
        except Exception:
            return ''
    gtk_text = _read_clipboard_gtk()
    if gtk_text:
        return gtk_text
    for cmd in (
        ['wl-paste', '--no-newline'],
        ['xclip', '-o', '-selection', 'clipboard'],
    ):
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=3,
            )
            if proc.returncode == 0:
                return proc.stdout
        except Exception:
            continue
    return ''


def _open_with_os(path: str) -> bool:
    """Open a local file or directory in the OS default viewer / file manager."""
    if not path or not os.path.exists(path):
        return False
    try:
        if sys.platform == 'win32':
            os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
        return True
    except OSError:
        return False


def _rasterize_pdf_to_data_urls(pdf_path: str, dpi: int = 160) -> List[str]:
    """Render each page of a PDF into a base64 PNG data URL for WebView display."""
    doc = pymupdf.open(pdf_path)
    zoom = dpi / 72.0
    mat = pymupdf.Matrix(zoom, zoom)
    pages: List[str] = []
    try:
        for idx in range(len(doc)):
            pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
            b64 = base64.b64encode(pix.tobytes('png')).decode('ascii')
            pages.append(f'data:image/png;base64,{b64}')
    finally:
        doc.close()
    return pages


def _dialog_type(kind: str):
    """Resolve pywebview file dialog enum safely across versions."""
    fd = getattr(webview, 'FileDialog', None)
    if kind == 'save':
        return getattr(fd, 'SAVE', getattr(webview, 'SAVE_DIALOG', None))
    return getattr(fd, 'OPEN', getattr(webview, 'OPEN_DIALOG', None))


class GlassApi:
    """Python backend bridge exposed to ui.html via pywebview js_api."""

    def __init__(self, project_root: Optional[str] = None) -> None:
        user_root = get_user_data_root() if project_root is None else os.path.abspath(project_root)
        self.project_root = user_root
        self.user_data_root = user_root
        self.glyph_bank_dir = os.path.join(user_root, 'glyph_bank')
        self.metrics_path = os.path.join(user_root, 'glyph_metrics.json')
        self.profile_path = os.path.join(user_root, 'ink_profile.json')
        self.state_path = os.path.join(user_root, 'config', 'app_state.json')
        self.live_pdf_path = os.path.join(user_root, 'output', '_gui_preview', 'live_preview.pdf')
        self.sample_path = get_resource_path('samples', 'ai_homework_demo.md')
        self.patches_dir = os.path.join(user_root, 'patches')
        self.custom_pdf_path = os.path.join(self.patches_dir, 'custom_patch_todo.pdf')
        self.custom_layout_path = os.path.join(self.patches_dir, 'custom_patch_layout.json')
        self.user_templates_dir = os.path.join(user_root, 'templates')
        self.starter_pdf_path = os.path.join(self.user_templates_dir, 'sampling_template.pdf')
        self.starter_layout_path = os.path.join(self.user_templates_dir, 'template_layout.json')

        self._window: Any = None
        self._is_maximized = False
        self._normal_bounds: Optional[Tuple[int, int, int, int]] = None
        self._render_lock = threading.Lock()
        self._thumb_cache: Dict[str, Tuple[float, str]] = {}

        self._seed = 20261204
        self._last_export_dir = os.path.join(user_root, 'output')
        self._last_missing_tokens: List[Tuple[str, int]] = []
        self._preserved_geometry: Optional[List[int]] = None
        self._onboarding_dismissed = False

    def attach_window(self, window: Any) -> None:
        self._window = window

    # ------------------------------------------------------------------
    # Window chrome controls
    # ------------------------------------------------------------------
    def window_minimize(self) -> Dict[str, Any]:
        if self._window is not None:
            self._window.minimize()
        return {'ok': True}

    def window_toggle_maximize(self) -> Dict[str, Any]:
        if self._window is None:
            return {'maximized': False}
        if sys.platform == 'win32':
            try:
                from System import Action
                from System.Drawing import Rectangle
                from webview.platforms import winforms

                inst = winforms.BrowserView.instances.get(self._window.uid)
                if inst is not None:
                    state_box = {'maximized': self._is_maximized}

                    def _toggle() -> None:
                        scr = winforms.WinForms.Screen.FromControl(inst)
                        wa = scr.WorkingArea
                        currently_max = (
                            inst.WindowState == winforms.WinForms.FormWindowState.Maximized
                        ) or (
                            abs(inst.Left - wa.X) <= 8
                            and abs(inst.Top - wa.Y) <= 8
                            and abs(inst.Width - wa.Width) <= 8
                            and abs(inst.Height - wa.Height) <= 8
                        )
                        if currently_max:
                            inst.WindowState = winforms.WinForms.FormWindowState.Normal
                            if self._normal_bounds is not None:
                                nx, ny, nw, nh = self._normal_bounds
                            else:
                                scale = float(getattr(inst, '_scale', 1.0) or 1.0)
                                nw = min(wa.Width, int(1360 * scale))
                                nh = min(wa.Height, int(860 * scale))
                                nx = wa.X + (wa.Width - nw) // 2
                                ny = wa.Y + (wa.Height - nh) // 2
                            inst.Bounds = Rectangle(nx, ny, nw, nh)
                            self._is_maximized = False
                        else:
                            if inst.WindowState == winforms.WinForms.FormWindowState.Normal:
                                self._normal_bounds = (inst.Left, inst.Top, inst.Width, inst.Height)
                            inst.WindowState = winforms.WinForms.FormWindowState.Normal
                            inst.Bounds = Rectangle(wa.X, wa.Y, wa.Width, wa.Height)
                            self._is_maximized = True
                        state_box['maximized'] = self._is_maximized

                    inst.Invoke(Action(_toggle))
                    return state_box
            except Exception:
                pass
        elif sys.platform == 'darwin':
            try:
                import Foundation
                from PyObjCTools import AppHelper

                native_win = getattr(self._window, 'native', None)
                if native_win is not None:
                    done = threading.Event()
                    state_box = {'maximized': self._is_maximized}

                    def _toggle_mac() -> None:
                        try:
                            frame = native_win.frame()
                            scr = native_win.screen()
                            vf = scr.visibleFrame() if scr is not None else frame
                            currently_max = self._is_maximized or (
                                abs(float(frame.origin.x) - float(vf.origin.x)) <= 8
                                and abs(float(frame.origin.y) - float(vf.origin.y)) <= 8
                                and abs(float(frame.size.width) - float(vf.size.width)) <= 8
                                and abs(float(frame.size.height) - float(vf.size.height)) <= 8
                            )
                            if currently_max:
                                if self._normal_bounds is not None:
                                    nx, ny, nw, nh = self._normal_bounds
                                else:
                                    nw = min(float(vf.size.width), 1360.0)
                                    nh = min(float(vf.size.height), 860.0)
                                    nx = float(vf.origin.x) + (float(vf.size.width) - nw) / 2.0
                                    ny = float(vf.origin.y) + (float(vf.size.height) - nh) / 2.0
                                rect = Foundation.NSMakeRect(nx, ny, nw, nh)
                                native_win.setFrame_display_animate_(rect, True, False)
                                self._is_maximized = False
                            else:
                                self._normal_bounds = (
                                    float(frame.origin.x),
                                    float(frame.origin.y),
                                    float(frame.size.width),
                                    float(frame.size.height),
                                )
                                native_win.setFrame_display_animate_(vf, True, False)
                                self._is_maximized = True
                            state_box['maximized'] = self._is_maximized
                        finally:
                            done.set()

                    AppHelper.callAfter(_toggle_mac)
                    done.wait(timeout=2.0)
                    return state_box
            except Exception:
                pass

        if sys.platform not in ('win32', 'darwin'):
            linux_state = self._linux_toggle_maximize()
            if linux_state is not None:
                return linux_state

        if self._is_maximized:
            self._window.restore()
            self._is_maximized = False
        else:
            self._window.maximize()
            self._is_maximized = True
        return {'maximized': self._is_maximized}

    def _linux_toggle_maximize(self) -> Optional[Dict[str, Any]]:
        """Toggle maximize on GTK; pywebview's restore() never calls unmaximize()."""
        try:
            from gi.repository import GLib

            native = getattr(self._window, 'native', None)
            if native is None or not hasattr(native, 'is_maximized'):
                return None

            result: Dict[str, Any] = {}
            done = threading.Event()

            def _toggle() -> None:
                try:
                    is_max = bool(native.is_maximized())
                    if is_max:
                        native.unmaximize()
                    else:
                        native.maximize()
                    self._is_maximized = not is_max
                    result['maximized'] = self._is_maximized
                finally:
                    done.set()
                return False

            GLib.idle_add(_toggle)
            done.wait(timeout=1.5)
            return result or None
        except Exception:
            return None

    def window_close(self) -> Dict[str, Any]:
        if self._window is not None:
            self._window.destroy()
        return {'ok': True}

    def window_begin_drag(self) -> Dict[str, Any]:
        """Start a native GTK window move for the frameless Linux window.

        pywebview's built-in JS drag sends global screen coordinates, which are
        offset on multi-monitor setups. Delegating to the window manager via
        Gtk.Window.begin_move_drag avoids that and works on X11 and Wayland.
        """
        if sys.platform in ('win32', 'darwin') or self._window is None:
            return {'ok': False}
        try:
            import gi

            gi.require_version('Gtk', '3.0')
            gi.require_version('Gdk', '3.0')
            from gi.repository import Gdk, Gtk

            native = getattr(self._window, 'native', None)
            if native is None:
                return {'ok': False}
            seat = Gdk.Display.get_default().get_default_seat()
            _screen, x, y = seat.get_pointer().get_position()
            native.begin_move_drag(1, int(x), int(y), Gtk.get_current_event_time())
            return {'ok': True}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    # ------------------------------------------------------------------
    # Options & persistent state helpers
    # ------------------------------------------------------------------
    def _build_options(self, opts: Optional[Dict[str, Any]] = None) -> RenderOptions:
        opts = opts or {}
        if 'seed' in opts and opts['seed'] is not None:
            self._seed = int(opts['seed'])
        font_pct = float(opts.get('font_scale_pct', 100))
        spacing_pct = float(opts.get('line_spacing_pct', 100))
        return RenderOptions(
            paper_style=str(opts.get('paper_style', 'ruled')),
            mode='auto',
            font_scale=round(font_pct / 100.0, 2),
            line_spacing_scale=round(spacing_pct / 100.0, 2),
            typo_count=int(opts.get('typos', 0)),
            clean_ai=bool(opts.get('clean_ai', True)),
            seed=self._seed,
            glyph_bank_dir=self.glyph_bank_dir,
            fallback_mode='auto',
        )

    def _thumb_data_url(self, sample_file: str) -> str:
        if not sample_file or not os.path.exists(sample_file):
            return ''
        try:
            mtime = os.path.getmtime(sample_file)
            cached = self._thumb_cache.get(sample_file)
            if cached and cached[0] == mtime:
                return cached[1]
            with open(sample_file, 'rb') as f:
                b64 = base64.b64encode(f.read()).decode('ascii')
            url = f'data:image/png;base64,{b64}'
            self._thumb_cache[sample_file] = (mtime, url)
            return url
        except OSError:
            return ''

    def _resolve_bundled_template(self, filename: str) -> str:
        """Locate a bundled template resource across dev, PyInstaller, and portable layouts."""
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates = [
            get_resource_path('templates', filename),
            get_resource_path(filename),
            os.path.join(exe_dir, filename),
            os.path.join(exe_dir, 'templates', filename),
        ]
        for cand in candidates:
            if cand and os.path.exists(cand):
                return os.path.abspath(cand)
        return ''

    def _ensure_starter_template_files(self) -> Tuple[str, str]:
        """Ensure starter 2-page sampling_template.pdf and template_layout.json exist in user templates dir."""
        os.makedirs(self.user_templates_dir, exist_ok=True)
        if not os.path.exists(self.starter_pdf_path):
            bundled_pdf = self._resolve_bundled_template('sampling_template.pdf')
            if bundled_pdf and os.path.abspath(bundled_pdf) != os.path.abspath(self.starter_pdf_path):
                shutil.copy2(bundled_pdf, self.starter_pdf_path)
            elif not os.path.exists(self.starter_pdf_path):
                import generate_template as gt
                fontname, fontfile = gt._resolve_ui_font()
                gt.generate_sampling_template(self.starter_pdf_path, fontname, fontfile)

        if not os.path.exists(self.starter_layout_path):
            bundled_layout = self._resolve_bundled_template('template_layout.json')
            if bundled_layout and os.path.abspath(bundled_layout) != os.path.abspath(self.starter_layout_path):
                shutil.copy2(bundled_layout, self.starter_layout_path)

        return self.starter_pdf_path, self.starter_layout_path

    def _count_personal_glyphs(self) -> int:
        """Return number of distinct tokens currently stored in the user's personal glyph bank."""
        return len(list_glyph_bank_summary(
            metrics_path=self.metrics_path,
            base_dir=os.path.dirname(self.metrics_path),
        ))

    def get_initial_state(self) -> Dict[str, Any]:
        try:
            self._ensure_starter_template_files()
        except Exception:
            pass

        draft_text = ''
        paper_style = 'ruled'
        typos = 0
        clean_ai = True
        font_scale_pct = 100
        line_spacing_pct = 100

        loaded = False
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                draft_text = data.get('draft_text', '')
                paper_style = str(data.get('paper_style', 'ruled'))
                typos = int(data.get('typos', 0))
                clean_ai = bool(data.get('clean_ai', True))
                font_scale_pct = int(round(float(data.get('font_scale', 1.0)) * 100))
                line_spacing_pct = int(round(float(data.get('line_spacing_scale', 1.0)) * 100))
                self._seed = int(data.get('seed', 20261204))
                self._last_export_dir = data.get('last_export_dir', self._last_export_dir)
                self._onboarding_dismissed = bool(data.get('onboarding_dismissed', False))
                geom = data.get('geometry')
                if isinstance(geom, list) and len(geom) == 4:
                    self._preserved_geometry = [int(v) for v in geom]
                loaded = True
            except Exception:
                loaded = False

        if not loaded and os.path.exists(self.sample_path):
            try:
                with open(self.sample_path, 'r', encoding='utf-8') as f:
                    draft_text = f.read()
            except OSError:
                draft_text = ''

        missing_tokens: List[List[Any]] = []
        if draft_text.strip():
            try:
                options = self._build_options({
                    'paper_style': paper_style,
                    'typos': typos,
                    'clean_ai': clean_ai,
                    'font_scale_pct': font_scale_pct,
                    'line_spacing_pct': line_spacing_pct,
                    'seed': self._seed,
                })
                _, stats = analyze_markdown(draft_text, options)
                self._last_missing_tokens = list(stats.missing_tokens)
                missing_tokens = [[tok, int(cnt)] for tok, cnt in self._last_missing_tokens]
            except Exception:
                missing_tokens = []

        personal_glyph_count = self._count_personal_glyphs()
        has_personal_glyphs = personal_glyph_count > 0
        should_show_onboarding = (not has_personal_glyphs) and (not self._onboarding_dismissed)

        return {
            'draft_text': draft_text,
            'paper_style': paper_style,
            'typos': typos,
            'clean_ai': clean_ai,
            'font_scale_pct': font_scale_pct,
            'line_spacing_pct': line_spacing_pct,
            'seed': self._seed,
            'missing_tokens': missing_tokens,
            'live_pdf_exists': os.path.exists(self.live_pdf_path),
            'has_personal_glyphs': has_personal_glyphs,
            'personal_glyph_count': personal_glyph_count,
            'should_show_onboarding': should_show_onboarding,
            'starter_template_path': self.starter_pdf_path,
            'starter_template_exists': os.path.exists(self.starter_pdf_path),
        }

    def save_state(self, state: Dict[str, Any]) -> Dict[str, Any]:
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        existing_geom = self._preserved_geometry
        if existing_geom is None and os.path.exists(self.state_path):
            try:
                with open(self.state_path, 'r', encoding='utf-8') as f:
                    old = json.load(f)
                if isinstance(old.get('geometry'), list) and len(old['geometry']) == 4:
                    existing_geom = old['geometry']
            except Exception:
                pass

        if 'seed' in state and state['seed'] is not None:
            self._seed = int(state['seed'])
        if 'onboarding_dismissed' in state:
            self._onboarding_dismissed = bool(state['onboarding_dismissed'])

        payload: Dict[str, Any] = {
            'draft_text': str(state.get('draft_text', '')),
            'paper_style': str(state.get('paper_style', 'ruled')),
            'typos': int(state.get('typos', 0)),
            'clean_ai': bool(state.get('clean_ai', True)),
            'font_scale': round(float(state.get('font_scale_pct', 100)) / 100.0, 2),
            'line_spacing_scale': round(float(state.get('line_spacing_pct', 100)) / 100.0, 2),
            'seed': self._seed,
            'last_export_dir': self._last_export_dir,
            'onboarding_dismissed': self._onboarding_dismissed,
        }
        if existing_geom is not None:
            payload['geometry'] = existing_geom

        try:
            with open(self.state_path, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            return {'ok': True}
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}

    def read_clipboard(self) -> Dict[str, Any]:
        return {'text': _read_clipboard()}

    def load_sample(self) -> Dict[str, Any]:
        if not os.path.exists(self.sample_path):
            return {'ok': False, 'text': ''}
        try:
            with open(self.sample_path, 'r', encoding='utf-8') as f:
                return {'ok': True, 'text': f.read()}
        except OSError as exc:
            return {'ok': False, 'text': '', 'error': str(exc)}

    # ------------------------------------------------------------------
    # Preflight, Render, Seed Reroll, PDF Export
    # ------------------------------------------------------------------
    def preflight_scan(self, text: str, opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not text or not text.strip():
            self._last_missing_tokens = []
            return {'missing_tokens': [], 'missing_count': 0}
        try:
            options = self._build_options(opts)
            _, stats = analyze_markdown(text, options)
            self._last_missing_tokens = list(stats.missing_tokens)
            return {
                'missing_tokens': [[tok, int(cnt)] for tok, cnt in self._last_missing_tokens],
                'missing_count': len(self._last_missing_tokens),
            }
        except Exception:
            return {
                'missing_tokens': [[tok, int(cnt)] for tok, cnt in self._last_missing_tokens],
                'missing_count': len(self._last_missing_tokens),
            }

    def render_preview(self, text: str, opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not text or not text.strip():
            return {'ok': False, 'empty': True, 'error': 'empty'}

        opts = opts or {}
        self.save_state({'draft_text': text, **opts})
        options = self._build_options(opts)

        with self._render_lock:
            try:
                os.makedirs(os.path.dirname(self.live_pdf_path), exist_ok=True)
                stats: RenderStats = render_markdown_to_pdf(
                    text,
                    out_pdf=self.live_pdf_path,
                    options=options,
                    preview_dir=None,
                )
                if stats.aborted:
                    return {'ok': False, 'aborted': True, 'error': 'aborted'}
                pages = _rasterize_pdf_to_data_urls(self.live_pdf_path, dpi=160)
                self._last_missing_tokens = list(stats.missing_tokens)
                return {
                    'ok': True,
                    'pages': pages,
                    'page_count': int(stats.page_count),
                    'hit_rate_pct': round(float(stats.hit_rate) * 100.0, 1),
                    'lines_rendered': int(stats.lines_rendered),
                    'missing_tokens': [[tok, int(cnt)] for tok, cnt in self._last_missing_tokens],
                    'pdf_exists': os.path.exists(self.live_pdf_path),
                }
            except Exception as exc:
                return {'ok': False, 'error': str(exc)}

    def reroll_seed(self) -> Dict[str, Any]:
        self._seed = random.randint(100000, 99999999)
        return {'seed': self._seed}

    def open_live_pdf(self) -> Dict[str, Any]:
        return {'ok': _open_with_os(self.live_pdf_path)}

    def export_pdf(self, text: str, opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not text or not text.strip():
            return {'ok': False, 'empty': True}
        if self._window is None:
            return {'ok': False, 'error': 'Window unavailable'}

        try:
            os.makedirs(self._last_export_dir, exist_ok=True)
        except OSError:
            self._last_export_dir = os.path.join(self.user_data_root, 'output')
            os.makedirs(self._last_export_dir, exist_ok=True)
        dlg_result = self._window.create_file_dialog(
            _dialog_type('save'),
            directory=self._last_export_dir,
            save_filename='Handwritten_Homework.pdf',
            file_types=('PDF Files (*.pdf)',),
        )
        if not dlg_result:
            return {'ok': False, 'cancelled': True}

        out_path = dlg_result[0] if isinstance(dlg_result, (list, tuple)) else str(dlg_result)
        if not out_path:
            return {'ok': False, 'cancelled': True}
        if not out_path.lower().endswith('.pdf'):
            out_path += '.pdf'

        self._last_export_dir = os.path.dirname(os.path.abspath(out_path))
        options = self._build_options(opts)
        try:
            stats = render_markdown_to_pdf(text, out_pdf=out_path, options=options)
            self.save_state({'draft_text': text, **(opts or {})})
            return {
                'ok': True,
                'path': out_path,
                'filename': os.path.basename(out_path),
                'dir_path': self._last_export_dir,
                'page_count': int(stats.page_count),
            }
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def open_folder(self, folder_path: str) -> Dict[str, Any]:
        return {'ok': _open_with_os(folder_path)}

    # ------------------------------------------------------------------
    # Glyph Patch Center (mirroring gui/glyph_dialog.py)
    # ------------------------------------------------------------------
    def get_glyph_dialog_data(self, text: str = '', opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        scan = self.preflight_scan(text, opts)
        base_dir = os.path.dirname(self.metrics_path)
        items = list_glyph_bank_summary(metrics_path=self.metrics_path, base_dir=base_dir)
        gallery = [
            {
                'token': str(info['token']),
                'variant_count': int(info['variant_count']),
                'thumb': self._thumb_data_url(str(info.get('sample_file', ''))),
            }
            for info in items
        ]
        return {
            'missing_tokens': scan['missing_tokens'],
            'gallery': gallery,
            'custom_pdf_exists': os.path.exists(self.custom_pdf_path),
            'custom_layout_exists': os.path.exists(self.custom_layout_path),
            'personal_glyph_count': len(gallery),
            'has_personal_glyphs': len(gallery) > 0,
            'starter_template_exists': os.path.exists(self.starter_pdf_path),
        }

    def generate_patch_template(self, tokens: List[str]) -> Dict[str, Any]:
        clean_tokens = [str(t) for t in (tokens or []) if str(t)]
        if not clean_tokens:
            return {'ok': False, 'no_tokens': True}
        os.makedirs(self.patches_dir, exist_ok=True)
        try:
            bundle = generate_custom_patch_template(
                tokens=clean_tokens,
                out_pdf=self.custom_pdf_path,
                out_layout_json=self.custom_layout_path,
                variants_per_token=3,
            )
            return {
                'ok': True,
                'filename': os.path.basename(bundle.pdf_path),
                'page_count': int(bundle.page_count),
                'total_slots': int(bundle.total_slots),
            }
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def open_custom_patch_pdf(self) -> Dict[str, Any]:
        return {'ok': _open_with_os(self.custom_pdf_path)}

    def open_patches_folder(self) -> Dict[str, Any]:
        os.makedirs(self.patches_dir, exist_ok=True)
        return {'ok': _open_with_os(self.patches_dir)}

    def _run_patch_import(self, paths: List[str], replace_existing: bool) -> Dict[str, Any]:
        if not os.path.exists(self.custom_layout_path):
            return {'ok': False, 'missing_layout': True}
        try:
            result = import_filled_patch(
                paths,
                layout_json_path=self.custom_layout_path,
                glyph_bank_dir=self.glyph_bank_dir,
                metrics_path=self.metrics_path,
                profile_path=self.profile_path,
                replace_existing=bool(replace_existing),
            )
            personal_glyph_count = self._count_personal_glyphs()
            return {
                'ok': True,
                'variants_added': int(result.variants_added),
                'pages_processed': int(result.pages_processed),
                'aligned_pages': int(result.aligned_pages),
                'tokens_updated': list(result.tokens_updated),
                'replaced_tokens': list(result.replaced_tokens),
                'warnings': list(result.warnings),
                'personal_glyph_count': personal_glyph_count,
                'has_personal_glyphs': personal_glyph_count > 0,
            }
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def pick_and_import_patch_files(self, replace_existing: bool = False) -> Dict[str, Any]:
        if self._window is None:
            return {'ok': False, 'error': 'Window unavailable'}
        dlg_result = self._window.create_file_dialog(
            _dialog_type('open'),
            directory=self.patches_dir if os.path.exists(self.patches_dir) else self.project_root,
            allow_multiple=True,
            file_types=('PDF & Images (*.pdf;*.png;*.jpg;*.jpeg)',),
        )
        if not dlg_result:
            return {'ok': False, 'cancelled': True}
        paths = list(dlg_result) if isinstance(dlg_result, (list, tuple)) else [str(dlg_result)]
        paths = [p for p in paths if p and os.path.exists(p)]
        if not paths:
            return {'ok': False, 'cancelled': True}
        return self._run_patch_import(paths, replace_existing)

    def import_dropped_patch_files(
        self,
        files_payload: List[Dict[str, str]],
        replace_existing: bool = False,
    ) -> Dict[str, Any]:
        if not os.path.exists(self.custom_layout_path):
            return {'ok': False, 'missing_layout': True}
        if not files_payload:
            return {'ok': False, 'cancelled': True}

        tmp_dir = os.path.join(self.patches_dir, '_tmp_drop', uuid.uuid4().hex[:8])
        os.makedirs(tmp_dir, exist_ok=True)
        temp_paths: List[str] = []
        try:
            for idx, item in enumerate(files_payload):
                raw_name = os.path.basename(str(item.get('name', f'drop_{idx}.pdf')))
                safe_name = ''.join(c for c in raw_name if c not in '<>:"/\\|?*') or f'drop_{idx}.pdf'
                data_b64 = str(item.get('data_b64', ''))
                if ',' in data_b64 and data_b64.startswith('data:'):
                    data_b64 = data_b64.split(',', 1)[1]
                target = os.path.join(tmp_dir, f'{idx}_{safe_name}')
                with open(target, 'wb') as f:
                    f.write(base64.b64decode(data_b64))
                temp_paths.append(target)
            return self._run_patch_import(temp_paths, replace_existing)
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # First-Time Onboarding & 2-Page Starter Template Center
    # ------------------------------------------------------------------
    def dismiss_onboarding(self, dismissed: bool = True) -> Dict[str, Any]:
        self._onboarding_dismissed = bool(dismissed)
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        data: Dict[str, Any] = {}
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        data['onboarding_dismissed'] = self._onboarding_dismissed
        try:
            with open(self.state_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return {'ok': True, 'onboarding_dismissed': self._onboarding_dismissed}
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}

    def open_starter_template(self) -> Dict[str, Any]:
        try:
            pdf_path, _ = self._ensure_starter_template_files()
            return {'ok': _open_with_os(pdf_path), 'path': pdf_path, 'dir_path': self.user_templates_dir}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def save_starter_template_as(self) -> Dict[str, Any]:
        try:
            pdf_path, _ = self._ensure_starter_template_files()
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        if self._window is None:
            return {'ok': False, 'error': 'Window unavailable'}
        dlg_result = self._window.create_file_dialog(
            _dialog_type('save'),
            directory=os.path.expanduser('~'),
            save_filename='sampling_template.pdf',
            file_types=('PDF Files (*.pdf)',),
        )
        if not dlg_result:
            return {'ok': False, 'cancelled': True}
        target = str(dlg_result[0] if isinstance(dlg_result, (list, tuple)) else dlg_result)
        if not target.lower().endswith('.pdf'):
            target += '.pdf'
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target)) or '.', exist_ok=True)
            shutil.copy2(pdf_path, target)
            return {
                'ok': True,
                'path': target,
                'filename': os.path.basename(target),
                'dir_path': os.path.dirname(os.path.abspath(target)),
            }
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}

    def open_starter_templates_folder(self) -> Dict[str, Any]:
        try:
            self._ensure_starter_template_files()
        except Exception:
            os.makedirs(self.user_templates_dir, exist_ok=True)
        return {'ok': _open_with_os(self.user_templates_dir), 'dir_path': self.user_templates_dir}

    def _run_starter_import(self, paths: List[str], replace_existing: bool = True) -> Dict[str, Any]:
        try:
            _, layout_path = self._ensure_starter_template_files()
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        if not os.path.exists(layout_path):
            return {'ok': False, 'error': 'Starter template_layout.json not found'}
        try:
            result = import_filled_patch(
                paths,
                layout_json_path=layout_path,
                glyph_bank_dir=self.glyph_bank_dir,
                metrics_path=self.metrics_path,
                profile_path=self.profile_path,
                replace_existing=bool(replace_existing),
                template_kind='sampling',
            )
            if result.variants_added > 0:
                self.dismiss_onboarding(True)
            personal_glyph_count = self._count_personal_glyphs()
            return {
                'ok': True,
                'variants_added': int(result.variants_added),
                'pages_processed': int(result.pages_processed),
                'aligned_pages': int(result.aligned_pages),
                'tokens_updated': list(result.tokens_updated),
                'replaced_tokens': list(result.replaced_tokens),
                'warnings': list(result.warnings),
                'personal_glyph_count': personal_glyph_count,
                'has_personal_glyphs': personal_glyph_count > 0,
            }
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def pick_and_import_starter_template(self, replace_existing: bool = True) -> Dict[str, Any]:
        if self._window is None:
            return {'ok': False, 'error': 'Window unavailable'}
        dlg_result = self._window.create_file_dialog(
            _dialog_type('open'),
            directory=self.user_templates_dir if os.path.exists(self.user_templates_dir) else self.project_root,
            allow_multiple=True,
            file_types=('PDF & Images (*.pdf;*.png;*.jpg;*.jpeg)',),
        )
        if not dlg_result:
            return {'ok': False, 'cancelled': True}
        paths = list(dlg_result) if isinstance(dlg_result, (list, tuple)) else [str(dlg_result)]
        paths = [p for p in paths if p and os.path.exists(p)]
        if not paths:
            return {'ok': False, 'cancelled': True}
        return self._run_starter_import(paths, replace_existing)

    def import_dropped_starter_template(
        self,
        files_payload: List[Dict[str, str]],
        replace_existing: bool = True,
    ) -> Dict[str, Any]:
        if not files_payload:
            return {'ok': False, 'cancelled': True}

        tmp_dir = os.path.join(self.patches_dir, '_tmp_drop', uuid.uuid4().hex[:8])
        os.makedirs(tmp_dir, exist_ok=True)
        temp_paths: List[str] = []
        try:
            for idx, item in enumerate(files_payload):
                raw_name = os.path.basename(str(item.get('name', f'starter_{idx}.pdf')))
                safe_name = ''.join(c for c in raw_name if c not in '<>:"/\\|?*') or f'starter_{idx}.pdf'
                data_b64 = str(item.get('data_b64', ''))
                if ',' in data_b64 and data_b64.startswith('data:'):
                    data_b64 = data_b64.split(',', 1)[1]
                target = os.path.join(tmp_dir, f'{idx}_{safe_name}')
                with open(target, 'wb') as f:
                    f.write(base64.b64decode(data_b64))
                temp_paths.append(target)
            return self._run_starter_import(temp_paths, replace_existing)
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def _acquire_webview_storage(primary_dir: str) -> Tuple[str, Optional[Any], bool]:
    """Acquire an exclusive lock on the primary WebView2 storage dir, or fall back to a temp dir."""
    os.makedirs(primary_dir, exist_ok=True)
    lock_path = os.path.join(primary_dir, '.webview.lock')
    if sys.platform == 'win32':
        import msvcrt
        lock_file = open(lock_path, 'a+b')
        try:
            lock_file.seek(0)
            if lock_file.tell() == 0:
                lock_file.write(b'0')
                lock_file.flush()
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            return primary_dir, lock_file, False
        except OSError:
            try:
                lock_file.close()
            except OSError:
                pass
            return tempfile.mkdtemp(prefix='hs_webview_'), None, True
    return primary_dir, None, False


def _capture_with_gdk(window: Any, out_path: str) -> bool:
    """Fallback: grab the window region from the X11/Wayland root via GDK."""
    try:
        import gi

        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, GLib

        done = threading.Event()
        result = {'ok': False}

        def _grab() -> bool:
            try:
                native = getattr(window, 'native', None)
                gdk_window = native.get_window() if native is not None else None
                if gdk_window is None:
                    return False
                width, height = native.get_size()
                x, y = gdk_window.get_origin()
                root = Gdk.get_default_root_window()
                pixbuf = Gdk.pixbuf_get_from_window(root, int(x), int(y), int(width), int(height))
                if pixbuf is not None:
                    pixbuf.savev(out_path, 'png', [], [])
                    result['ok'] = os.path.exists(out_path) and os.path.getsize(out_path) > 0
            except Exception:
                pass
            finally:
                done.set()
            return False

        GLib.idle_add(_grab)
        done.wait(timeout=8.0)
        return result['ok']
    except Exception:
        return False


def _capture_webview_png(window: Any, out_path: str, attempts: int = 2) -> Tuple[bool, str]:
    """Capture the live WebView, retrying once because WebKit snapshots can
    transiently fail right after a language switch or modal close."""
    last: Tuple[bool, str] = (False, 'unavailable')
    for attempt in range(max(1, attempts)):
        last = _capture_webview_png_once(window, out_path)
        if last[0]:
            return last
        if attempt + 1 < attempts:
            time.sleep(0.8)
    return last


def _capture_webview_png_once(window: Any, out_path: str) -> Tuple[bool, str]:
    """Capture the live WebView (macOS WKWebView snapshot with screencapture fallback)."""
    if sys.platform == 'darwin':
        try:
            import AppKit
            from PyObjCTools import AppHelper
            from webview.platforms import cocoa

            inst = cocoa.BrowserView.instances.get(window.uid)
            wk_view = getattr(inst, 'webview', None) if inst is not None else None
            if wk_view is not None:
                done = threading.Event()
                result: Dict[str, Any] = {'ok': False, 'err': ''}

                def _on_done(ns_image: Any, ns_error: Any) -> None:
                    try:
                        if ns_image is not None:
                            tiff = ns_image.TIFFRepresentation()
                            rep = AppKit.NSBitmapImageRep.imageRepWithData_(tiff) if tiff else None
                            png_type = getattr(
                                AppKit,
                                'NSBitmapImageFileTypePNG',
                                getattr(AppKit, 'NSPNGFileType', 4),
                            )
                            png_data = (
                                rep.representationUsingType_properties_(png_type, None)
                                if rep
                                else None
                            )
                            if png_data is not None and png_data.writeToFile_atomically_(out_path, True):
                                result['ok'] = True
                            else:
                                result['err'] = 'PNG encoding/write failed'
                        else:
                            result['err'] = str(ns_error)
                    except Exception as exc:
                        result['err'] = repr(exc)
                    finally:
                        done.set()

                def _take_snapshot() -> None:
                    try:
                        wk_view.takeSnapshotWithConfiguration_completionHandler_(None, _on_done)
                    except Exception as exc:
                        result['err'] = repr(exc)
                        done.set()

                AppHelper.callAfter(_take_snapshot)
                done.wait(timeout=12.0)
                if result['ok'] and os.path.exists(out_path):
                    return True, 'wkwebview_snapshot'
        except Exception:
            pass

        try:
            proc = subprocess.run(
                ['screencapture', '-x', out_path],
                capture_output=True,
                timeout=10,
            )
            if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                return True, 'screencapture'
        except Exception:
            pass

    if sys.platform not in ('win32', 'darwin'):
        # Linux/GTK: WebKit snapshot works from the main loop even when the
        # window is covered by other windows.
        try:
            import gi

            gi.require_version('Gtk', '3.0')
            gi.require_version('WebKit2', '4.1')
            from gi.repository import GLib, WebKit2
            from webview.platforms import gtk as gtk_backend

            inst = gtk_backend.BrowserView.instances.get(window.uid)
            wv = getattr(inst, 'webview', None) if inst is not None else None
            if wv is not None:
                done = threading.Event()
                result: Dict[str, Any] = {'ok': False}

                def _on_snapshot(view: Any, res: Any, _data: Any = None) -> None:
                    try:
                        surface = view.get_snapshot_finish(res)
                        surface.write_to_png(out_path)
                        result['ok'] = os.path.exists(out_path) and os.path.getsize(out_path) > 0
                    except Exception:
                        result['ok'] = False
                    finally:
                        done.set()

                def _take_snapshot() -> bool:
                    try:
                        wv.get_snapshot(
                            WebKit2.SnapshotRegion.VISIBLE,
                            WebKit2.SnapshotOptions.NONE,
                            None,
                            _on_snapshot,
                            None,
                        )
                    except Exception:
                        done.set()
                    return False

                GLib.idle_add(_take_snapshot)
                if done.wait(timeout=10.0) and result['ok']:
                    return True, 'webkit_snapshot'
        except Exception:
            pass

        if _capture_with_gdk(window, out_path):
            return True, 'gdk_root_crop'

    return False, 'unavailable'


def _run_smoke_capture(window: Any, api: GlassApi, out_dir: str) -> None:
    """Automated GUI smoke test & screenshot capture triggered by HS_SMOKE_CAPTURE_DIR."""
    os.makedirs(out_dir, exist_ok=True)
    report: Dict[str, Any] = {
        'platform': sys.platform,
        'frozen': bool(getattr(sys, 'frozen', False)),
        'bundle_root': get_bundle_root(),
        'user_data_root': get_user_data_root(),
        'screenshots': {},
        'dom': {},
        'maximize_toggle': {},
        'errors': [],
    }
    try:
        if not window.events.shown.wait(20):
            raise RuntimeError('Window did not emit shown event within 20s')
        if not window.events.loaded.wait(25):
            raise RuntimeError('Window did not emit loaded event within 25s')

        hydrated = False
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                hydrated = bool(
                    window.evaluate_js(
                        "Boolean(window.pywebview && window.pywebview.api && "
                        "document.getElementById('answer-input') && "
                        "document.getElementById('answer-input').value.length > 0)"
                    )
                )
            except Exception:
                hydrated = False
            if hydrated:
                break
            time.sleep(0.25)

        if not hydrated:
            raise RuntimeError('UI failed to hydrate initial sample text within 15s')
        time.sleep(0.8)

        ob_open = bool(window.evaluate_js("Boolean(document.getElementById('onboarding-modal')?.classList.contains('open'))"))
        report['onboarding_visible_on_first_run'] = ob_open

        shot1 = os.path.join(out_dir, '01_startup_en.png')
        ok1, mode1 = _capture_webview_png(window, shot1)
        report['screenshots']['01_startup_en.png'] = {'ok': ok1, 'mode': mode1}

        if ob_open:
            window.evaluate_js("document.getElementById('btn-ob-next').click()")
            time.sleep(0.5)
            shot1b = os.path.join(out_dir, '01b_onboarding_steps.png')
            ok1b, mode1b = _capture_webview_png(window, shot1b)
            report['screenshots']['01b_onboarding_steps.png'] = {'ok': ok1b, 'mode': mode1b}
            window.evaluate_js("document.getElementById('btn-ob-skip').click()")
            time.sleep(0.4)
            report['onboarding_closed_after_skip'] = not bool(
                window.evaluate_js("Boolean(document.getElementById('onboarding-modal')?.classList.contains('open'))")
            )
            report['starter_banner_visible'] = not bool(
                window.evaluate_js("Boolean(document.getElementById('starter-banner')?.classList.contains('hidden'))")
            )

        window.evaluate_js("document.getElementById('btn-render').click()")
        rendered_count = 0
        render_deadline = time.time() + 75.0
        while time.time() < render_deadline:
            try:
                rendered_count = int(
                    window.evaluate_js("document.querySelectorAll('#preview-stage .page-frame img').length") or 0
                )
            except Exception:
                rendered_count = 0
            if rendered_count > 0:
                break
            time.sleep(0.5)

        if rendered_count <= 0:
            raise RuntimeError('Preview did not render any pages within 75s')
        time.sleep(1.0)

        shot2 = os.path.join(out_dir, '02_rendered_preview_en.png')
        ok2, mode2 = _capture_webview_png(window, shot2)
        report['screenshots']['02_rendered_preview_en.png'] = {'ok': ok2, 'mode': mode2}

        dom_info = window.evaluate_js(
            """(() => ({
                lang: document.documentElement.lang,
                kbd_hint: (document.querySelector('.kbd-hint') || {}).textContent || '',
                placeholder_has_cmd: ((document.getElementById('answer-input') || {}).placeholder || '').includes('⌘V'),
                rendered_pages: document.querySelectorAll('#preview-stage .page-frame img').length,
                status_text: (document.getElementById('footer-status') || {}).textContent || '',
                stats_pill: (document.getElementById('stats-pill') || {}).textContent || '',
                viewport: [window.innerWidth, window.innerHeight]
            }))()"""
        )
        report['dom'] = dom_info if isinstance(dom_info, dict) else {'raw': dom_info}

        window.evaluate_js("document.getElementById('btn-glyphs').click()")
        time.sleep(1.0)
        shot3 = os.path.join(out_dir, '03_glyphs_modal.png')
        ok3, mode3 = _capture_webview_png(window, shot3)
        report['screenshots']['03_glyphs_modal.png'] = {'ok': ok3, 'mode': mode3}

        window.evaluate_js("document.getElementById('btn-close-modal').click()")
        time.sleep(0.4)
        window.evaluate_js("document.querySelector('.lang-item[data-lang=\"zh-CN\"]').click()")
        time.sleep(0.8)
        shot4 = os.path.join(out_dir, '04_rendered_preview_zh.png')
        ok4, mode4 = _capture_webview_png(window, shot4)
        report['screenshots']['04_rendered_preview_zh.png'] = {'ok': ok4, 'mode': mode4}

        window.evaluate_js("document.querySelector('.lang-item[data-lang=\"en\"]').click()")
        time.sleep(0.4)

        r1 = api.window_toggle_maximize()
        time.sleep(0.4)
        r2 = api.window_toggle_maximize()
        time.sleep(0.4)
        report['maximize_toggle'] = {'first': r1, 'second': r2}

        if os.path.exists(api.live_pdf_path):
            doc = pymupdf.open(api.live_pdf_path)
            try:
                report['live_pdf_pages'] = len(doc)
                if len(doc) > 0:
                    zoom = 180.0 / 72.0
                    pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                    pdf_png = os.path.join(out_dir, '05_exported_pdf_page1.png')
                    pix.save(pdf_png)
                    report['screenshots']['05_exported_pdf_page1.png'] = {
                        'ok': os.path.exists(pdf_png),
                        'mode': 'pymupdf_180dpi',
                    }
            finally:
                doc.close()
        else:
            report['live_pdf_pages'] = 0

        report['app_state_exists'] = os.path.exists(api.state_path)
    except Exception as exc:
        report['errors'].append(repr(exc))
    finally:
        report_path = os.path.join(out_dir, 'smoke_report.json')
        try:
            with open(report_path, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
        except OSError:
            pass
        time.sleep(0.3)
        try:
            window.destroy()
        except Exception:
            pass


def main() -> int:
    ensure_user_data_dirs()
    if sys.platform not in ('win32', 'darwin'):
        try:
            import gi

            gi.require_version('Gtk', '3.0')
            from gi.repository import GLib

            GLib.set_prgname('handwriting-studio')
            GLib.set_application_name('Handwriting Studio')
        except Exception:
            pass
    api = GlassApi()
    smoke_dir = os.environ.get('HS_SMOKE_CAPTURE_DIR', '').strip()
    if sys.platform == 'win32':
        ui_url = Path(get_resource_path('ui.html')).as_uri()
        icon_path = get_resource_path('assets', 'app_icon.ico')
        gui: Optional[str] = 'edgechromium'
        use_http_server = False
    elif sys.platform == 'darwin':
        # Local Bottle HTTP server avoids WKWebView file:// sandboxing & localStorage issues
        ui_url = get_resource_path('ui.html')
        png_icon = get_resource_path('assets', 'app_icon.png')
        icon_path = png_icon if os.path.exists(png_icon) else get_resource_path('assets', 'app_icon.ico')
        gui = 'cocoa'
        use_http_server = True
    else:
        ui_url = get_resource_path('ui.html')
        png_icon = get_resource_path('assets', 'app_icon.png')
        icon_path = png_icon if os.path.exists(png_icon) else get_resource_path('assets', 'app_icon.ico')
        gui = None
        use_http_server = True

    primary_storage = get_user_data_path('config', 'webview_storage')
    storage_dir, lock_file, is_temp_storage = _acquire_webview_storage(primary_storage)

    try:
        window = webview.create_window(
            'Handwriting Studio',
            url=ui_url,
            js_api=api,
            frameless=True,
            easy_drag=False,
            width=1360,
            height=860,
            min_size=(1120, 720),
            background_color='#F5F5F7',
        )
        api.attach_window(window)
        webview.start(
            func=_run_smoke_capture if smoke_dir else None,
            args=(window, api, smoke_dir) if smoke_dir else None,
            gui=gui,
            http_server=use_http_server,
            private_mode=False,
            storage_path=storage_dir,
            icon=icon_path if icon_path and os.path.exists(icon_path) else None,
        )
    finally:
        if lock_file is not None:
            try:
                if sys.platform == 'win32':
                    import msvcrt
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            try:
                lock_file.close()
            except OSError:
                pass
        if is_temp_storage:
            shutil.rmtree(storage_dir, ignore_errors=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

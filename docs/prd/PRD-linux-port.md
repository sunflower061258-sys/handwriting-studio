# PRD: Handwriting Studio — Linux Port

Status: **Implemented (v1)** — 2026-12-06
Tanggal: 2026-12-06
Repo dasar: https://github.com/sunflower061258-sys/handwriting-studio (GPL-3.0)
Branch kerja: `linux-port`

---

## 1. Masalah

Upstream hanya merilis Windows & macOS. Di Linux:

- Tidak ada installer, `.desktop`, atau instruksi dependency sistem.
- `README` menyebut Linux nol kali; tidak ada CI Linux.
- `app_glass.py` sudah punya beberapa cabang POSIX (clipboard `wl-paste`/`xclip`,
  `xdg-open`, path XDG), tetapi belum pernah diuji/dirilis.
- Smoke-test GUI (`HS_SMOKE_CAPTURE_DIR`) tidak bisa mengambil screenshot di Linux
  (`mode: "unavailable"`).

Bukti dari uji langsung di mesin ini (Ubuntu 24.04.5, GNOME/X11, WebKitGTK 4.1,
Python 3.12.3, llvmpipe):

- `HS_SMOKE_CAPTURE_DIR=/tmp/opencode/hs-smoke python app_glass.py` **berhasil**:
  UI hydrate, onboarding muncul & bisa di-skip, preview 2 halaman, export PDF,
  toggle maximize, `errors: []`.
- 4 dari 5 screenshot gagal karena tidak ada jalur capture Linux.
- Paint pertama lambat (±10 dtk) di renderer software llvmpipe.
- Font CJK tersedia (Noto Sans CJK), clipboard & `xdg-open` sudah ada fallback.

Kesimpulan: ini **bukan** proyek "tulis ulang dari nol", melainkan port +
pemaketan + perbaikan integrasi desktop Linux.

---

## 2. Tujuan & Metrik Sukses

| Tujuan | Metrik |
|---|---|
| Bisa dipasang & dijalankan tanpa utak-atik manual | `bash scripts/linux_setup.sh && ./run.sh` sukses di Ubuntu 24.04 fresh |
| Fitur setara Windows/macOS | Render preview, export PDF, glyph bank, patch sheet, onboarding, 3 bahasa |
| Pengalaman desktop wajar | Window bisa digeser, minimize/maximize/close, ikon & desktop entry |
| Bisa dirilis | Artefak `.deb`, `.tar.gz`, dan (stretch) AppImage |
| Tidak regresi | `pytest` + smoke GUI hijau di CI Linux |

Target waktu: 2–3 hari kerja untuk v1 (tanpa AppImage).

---

## 3. Pengguna & Alur Utama

Pengguna: orang yang ingin menulis catatan AI/hasil ketik dengan tulisan tangannya
sendiri di Linux (Ubuntu/Debian prioritas).

Alur:

1. Install → buka dari app grid / terminal.
2. Onboarding: pilih bahasa → buka `sampling_template.pdf` → isi → drop balik.
3. Tempel Markdown/LaTeX → Render → cek preview A4.
4. Export PDF.
5. (Opsional) Glyph Patch Center untuk karakter yang belum ada.

---

## 4. Scope

### In

- Bootstrap Linux: cek dependency sistem, venv, install, launcher.
- Perbaikan integrasi GTK/WebKit:
  - drag window frameless (`pywebview-drag-region`),
  - tombol minimize/maximize/close,
  - clipboard X11 & Wayland,
  - screenshot smoke-test via WebKitGTK snapshot,
  - paint pertama cepat (matikan `backdrop-filter` di Linux / skeleton loading),
  - persistensi state & storage WebView.
- Paket:
  - `install.sh` (user-local, `~/.local/share` + `~/.local/bin`),
  - `.deb` (Depends: `python3-gi`, `gir1.2-webkit2-4.1`, `libwebkit2gtk-4.1-0`),
  - `.tar.gz` portabel dengan launcher,
  - AppImage = stretch goal (bundle WebKit berat; didokumentasikan).
- Desktop entry + ikon + MIME/PDF open.
- CI GitHub Actions (ubuntu-24.04): pytest + smoke GUI via `xvfb-run` + build deb.
- Dokumentasi: `README-LINUX.md` (install, dependency, troubleshooting layar
  putih/Wayland/llvmpipe, uninstall).

### Out (tidak dikerjakan di v1)

- Rewrite Rust/GPUI/Tauri.
- Perubahan pada engine sintesis tulisan (kecuali bug yang muncul di Linux).
- Windows/macOS packaging.
- Auto-update, tray icon, code signing.
- Dukungan distro selain Ubuntu/Debian (Fedora/Arch menyusul).

---

## 5. User Stories + Acceptance Criteria

**US-1 — Install**
Sebagai pengguna Ubuntu, saya bisa install dan membuka app tanpa membaca source.
- AC1: `bash scripts/linux_setup.sh` mendeteksi dependency yang kurang dan
  mencetak perintah `apt install` yang tepat.
- AC2: `./run.sh` membuka window ≤ 15 dtk di Ubuntu 24.04 X11.
- AC3: `handwriting-studio` tersedia di `~/.local/bin` dan muncul di app grid
  dengan ikon setelah `install.sh`.

**US-2 — Window**
- AC4: drag area toolbar menggeser window (frameless).
- AC5: minimize, maximize/restore, close berfungsi; state maximize konsisten.

**US-3 — Alur inti**
- AC6: paste dari clipboard berfungsi di X11 (`xclip`) dan Wayland (`wl-paste`).
- AC7: tombol Render menghasilkan preview 2 halaman dari sample.
- AC8: Export PDF menghasilkan file valid (`pdfinfo` = 2 halaman) dan dialog simpan muncul.
- AC9: ganti bahasa EN/繁中/简中 berfungsi; teks CJK tidak tofu.

**US-4 — Smoke test**
- AC10: `HS_SMOKE_CAPTURE_DIR=/tmp/hs-smoke ./run.sh` menghasilkan
  `smoke_report.json` dengan `platform: "linux"`, `errors: []`, dan 5/5
  screenshot `ok: true`.
- AC11: screenshot preview A4 menunjukkan halaman ter-render (bukan blank).

**US-5 — Paket**
- AC12: `.deb` terpasang di VM bersih; app jalan tanpa Python manual.
- AC13: artefak `.tar.gz` jalan di mesin dengan WebKitGTK 4.1 + PyGObject.
- AC14: CI hijau (pytest + smoke) dan menghasilkan `.deb`.

---

## 6. Keputusan Teknis

| Opsi | Penilaian | Rekomendasi |
|---|---|---|
| **A. Python + pywebview GTK (lanjutkan upstream)** | Sudah terbukti jalan di mesin ini; engine 6.4k baris & UI 3.8k baris dipakai ulang; risiko rendah | **Ya, untuk v1** |
| B. Tauri v2 + WebView + Python sidecar | Reuse `ui.html`, tapi tetap butuh Python (~50 MB) dan dua runtime; WebKitGTK sama saja | Cadangan jika ingin shell Rust |
| C. Rust + GPUI rewrite | GPUI 0.2.x, tanpa HTML/CSS, tanpa widget editor/PDF/LaTeX; rewrite total UI + engine = bulanan, API belum stabil | **Tidak** untuk proyek ini |

Alasan menolak GPUI secara spesifik:

- GPUI adalah framework Zed (crates.io 0.2.2, pre-1.0, breaking changes).
- Tidak ada WebView: seluruh `ui.html` (layout 3 kolom, modal, slider, i18n,
  drag & drop, preview PDF) harus dibangun ulang manual.
- Tidak ada renderer Markdown/LaTeX/PDF siap pakai; engine Python tetap dibutuhkan
  (via PyO3) atau ditulis ulang di Rust.
- Nilai aplikasi ini ada di engine + UI yang sudah ada, bukan di shell-nya.

Dependency sistem Linux (v1):

```
python3 (3.12+), python3-venv, python3-gi,
gir1.2-webkit2-4.1, libwebkit2gtk-4.1-0, libgtk-3-0,
fonts-noto-cjk, xdg-utils, xclip | wl-clipboard
```

---

## 7. Risiko & Mitigasi

| Risiko | Dampak | Mitigasi |
|---|---|---|
| WebKitGTK versi beda (4.0 vs 4.1) | app tidak start | Deteksi otomatis, pesan jelas; target Ubuntu 24.04+ (4.1) |
| PyGObject tidak bisa di-pip di venv | setup gagal | venv `--system-site-packages`, dokumentasikan |
| llvmpipe bikin paint pertama lambat | terlihat "hang" | matikan `backdrop-filter` via class `linux`, skeleton loading, ukur waktu paint |
| AppImage harus bundle WebKit (~100 MB) | rapuh | tunda ke v2; v1 `.deb` + `install.sh` |
| Upstream berubah | merge konflik | isolasi perubahan Linux di modul/script terpisah |
| Lisensi GPL-3.0 | kewajiban legal | pertahankan LICENSE, publikasikan source fork, cantumkan attribution |
| Wayland vs X11 | drag/dialog beda | uji keduanya; fallback `GDK_BACKEND=x11` didokumentasikan |

---

## 8. Rencana Eksekusi

| # | Task | Verifikasi |
|---|---|---|
| 0 | PRD + branch + commit | `git log` |
| 1 | `scripts/linux_setup.sh` + `run.sh` + cek dependency | jalankan di mesin ini |
| 2 | Perbaikan window: drag, min/max/close, state | uji manual + smoke `maximize_toggle` |
| 3 | Clipboard X11/Wayland | `xclip`/`wl-paste` end-to-end |
| 4 | Screenshot Linux (WebKitGTK `get_snapshot`, fallback X11) | 5/5 screenshot ok |
| 5 | Optimasi paint pertama (disable blur di Linux) | ukur waktu paint sebelum/sesudah |
| 6 | Packaging: desktop entry, ikon, `install.sh`, `.deb`, tar.gz | install di VM/`--root` test |
| 7 | CI: pytest + smoke `xvfb-run` + build deb | workflow hijau |
| 8 | Dokumentasi `README-LINUX.md` + update README utama | review |
| 9 | Tag rilis v2.4.1-linux.1 + artefak | unduh & jalankan artefak |

Setiap task: satu commit (`feat:`/`fix:`/`docs:`/`build:`), verifikasi, lanjut.

---

## 9. Pertanyaan Terbuka / Asumsi

1. **Target distro**: asumsi Ubuntu 24.04+ / Debian 12+ (WebKitGTK 4.1). Setuju?
2. **Format paket prioritas**: `.deb` + `install.sh` dulu, AppImage belakangan. Setuju?
3. **Rust**: apakah tujuan utamanya "app jalan di Linux" atau "belajar Rust/GPUI"?
   Jika belajar, saya sarankan spike terpisah (contoh: viewer A4 sederhana di GPUI),
   bukan rewrite aplikasi ini.
4. **Branding**: tetap "Handwriting Studio" (fork GPL dengan attribution) atau nama lain?
5. **Repo remote**: fork ini akan di-push ke akun GitHub mana? CI butuh repo remote.

---

## Lampiran — Bukti Uji Awal

```
platform: linux
onboarding_visible_on_first_run: true
onboarding_closed_after_skip: true
dom.rendered_pages: 2
dom.status_text: "Done: 2p · 24 lines"
maximize_toggle: {first: {maximized: true}, second: {maximized: false}}
errors: []
screenshots: 4x unavailable, 1x pymupdf_180dpi ok
window: 1360x860, frameless, IsViewable
```

Perintah: `HS_SMOKE_CAPTURE_DIR=/tmp/opencode/hs-smoke python app_glass.py`
pada salinan repo di `/tmp/opencode/hs` (venv `--system-site-packages`).

---

## Status Implementasi (2026-12-06)

| Task | Status | Bukti |
|---|---|---|
| 1. Setup + launcher | ✅ | `scripts/linux_setup.sh`, `./run.sh` |
| 2. Window drag/min/max/close | ✅ | drag native GTK (+200,+100), restore 1920→1360 |
| 3. Clipboard | ✅ | GTK async + fallback xclip/wl-paste |
| 4. Smoke screenshots | ✅ | 5/5 `webkit_snapshot` (6/6 fresh install) |
| 5. First paint | ✅ | FCP 7,6 dtk → ±2 dtk (font stack) |
| 6. Packaging | ✅ | `install.sh`, `scripts/build_deb.sh`, `.deb` 128 MB |
| 7. CI | ✅ | `.github/workflows/linux.yml` |
| 8. Dokumentasi | ✅ | `README-LINUX.md` + README utama |
| 9. Tag rilis | ✅ | `v2.4.1-linux.4` (lokal) |

Lingkungan verifikasi: Ubuntu 24.04, GNOME/X11, WebKitGTK 4.1, Mesa llvmpipe.

Fase 2 — **MCP server** — selesai di `v2.4.1-linux.2`
(lihat [PRD-mcp-server.md](PRD-mcp-server.md)).

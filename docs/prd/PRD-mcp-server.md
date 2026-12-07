# PRD: MCP Server untuk Handwriting Studio

Status: **Implemented (v1)** — 2026-12-07
Repo: `handwriting-studio-linux` (GPL-3.0)

---

## 1. Masalah

Saat ini satu-satunya cara memakai Handwriting Studio adalah membuka GUI,
copy-paste Markdown/LaTeX, lalu export. Agent AI tidak bisa memanggilnya
langsung. Untuk alur "agent menulis catatan → jadi PDF tulisan tangan", user
harus memindahkan teks secara manual.

## 2. Tujuan

- Agent bisa render catatan ke PDF tanpa GUI.
- Agent bisa memeriksa hasil (gambar halaman) sebelum menyerahkan ke user.
- Tidak ada network call / API key baru.
- Memakai engine dan data user yang sama dengan aplikasi desktop.

Metrik sukses:

- `handwriting-studio-mcp` start via stdio dan mendaftarkan 5 tool.
- Render 1 halaman < 5 dtk pada mesin uji.
- `get_page_image` mengembalikan image content yang valid.
- Path traversal ditolak.
- Test unit + handshake hijau.

## 3. Pengguna & Alur

Pengguna: agent (OpenCode/Claude) yang diminta membuat catatan tulisan tangan.

1. Agent memanggil `get_status` untuk cek glyph bank.
2. `analyze` untuk preflight coverage.
3. `render` → path PDF.
4. `get_page_image` untuk inspeksi visual.
5. `list_outputs` untuk mengambil hasil sebelumnya.

## 4. Scope

### In

- Server stdio headless (`mcp_server.py`), SDK resmi `mcp==2.3.0`.
- Tool: `get_status`, `analyze`, `render`, `get_page_image`, `list_outputs`.
- Output ke direktori data user (`output/`), preview PNG di `output/previews/`.
- Pembatasan path: hanya file di dalam `output/`.
- Launcher `handwriting-studio-mcp` di install user-local dan `.deb`.
- Dokumentasi konfigurasi OpenCode/Claude.
- Test unit + test transport stdio.

### Out (v1)

- Transport HTTP/SSE.
- Batch multi-note.
- Panggilan LLM dari server.
- Edit file di luar output dir.

## 5. User Stories + Acceptance Criteria

**US-1** — Agent bisa melihat kapabilitas.
- AC1: `handwriting-studio-mcp` start dan `list_tools` mengembalikan 5 tool.
- AC2: `get_status` memuat `user_data_root`, `has_personal_glyphs`, `output_pdf_count`.

**US-2** — Agent bisa render.
- AC3: `render` menulis PDF di `output/` dan mengembalikan `pdf_path` + `page_count`.
- AC4: Input kosong menghasilkan `{ok: false, error}`.
- AC5: `paper_style` invalid ditolak dengan pesan jelas.

**US-3** — Agent bisa inspeksi hasil.
- AC6: `get_page_image` mengembalikan `image` content PNG.
- AC7: `page` di luar rentang ditolak.
- AC8: `pdf_path` di luar `output/` ditolak (`ValueError`).

**US-4** — Instalasi.
- AC9: `install.sh` dan `.deb` menyediakan `handwriting-studio-mcp`.
- AC10: Data yang dipakai sama dengan GUI (`XDG_DATA_HOME/HandwritingStudio`).

## 6. Keputusan Teknis

| Keputusan | Alasan |
|---|---|
| SDK resmi `mcp==2.3.0` (`MCPServer`) | Protokol teruji; tidak menulis JSON-RPC sendiri |
| stdio | Paling sederhana & aman; tidak membuka port |
| Reuse `engine/` | Tidak menduplikasi renderer |
| `runtime_paths` yang sama | Glyph bank & output konsisten dengan GUI |
| Path allowlist ke `output/` | Mencegah agent membaca file arbitrer |
| Log ke stderr | stdout dipakai transport MCP |
| `HS_DATA_DIR` | Isolasi test/container |

Catatan: SDK 2.x mengganti nama `FastMCP` menjadi `MCPServer`; kode memakai API 2.x.

## 7. Risiko & Mitigasi

| Risiko | Mitigasi |
|---|---|
| Log/print mengacaukan stdio | Logging ke stderr; tidak ada `print` di tool |
| Render lama memblokir server | Satu proses per agent; lock render; operasi sequential |
| Path traversal | `realpath` + prefix `output/` |
| Ukuran image membanjiri context | DPI default 110, clamp 48–200 |
| Data bentrok GUI/MCP | Output filename unik (timestamp + slug + counter) |
| Perbedaan versi SDK | Pin `mcp==2.3.0` |

## 8. Rencana Eksekusi

| # | Task | Verifikasi |
|---|---|---|
| 1 | `mcp_server.py` + 5 tool | panggil langsung |
| 2 | Test unit tool | `unittest` hijau |
| 3 | Test handshake stdio | client SDK list tools + render |
| 4 | Launcher + requirements | `install.sh`, `.deb` |
| 5 | Dokumentasi | `docs/mcp.md`, README |
| 6 | CI | unittest discover (termasuk MCP) |

## 9. Status

- v1 (5 tool) selesai di `v2.4.1-linux.2`.
- v2 glyph tools selesai di `v2.4.1-linux.3`:
  - `list_glyphs` — token + variant count.
  - `generate_patch_sheet` — A4 patch sheet untuk token yang belum ada.
  - `import_glyph_sheet` — import sheet terisi → glyph bank + metrics + profile.
  - Auto layout: `<pdf>.json` → `patches/custom_patch_layout.json` → nama file
    (`sampling`/`patch`) → canonical `template_layout.json`.
  - Setelah import sukses, `onboarding_dismissed` di `config/app_state.json`
    di-set agar GUI tidak menampilkan wizard lagi.
- Test: 10 test MCP (9 unit + 1 transport) hijau.
- Artefak `.deb` menyertakan `handwriting-studio-mcp`.

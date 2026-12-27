# ADR 0002: Spike Rust + GPUI untuk versi Linux

- Status: **Ditolak** — keputusan: Python + GTK.
- Tanggal: 2026-12-06
- Konteks: [PRD Linux port](../prd/PRD-linux-port.md)
- Kode spike: diarsipkan di luar repo (`handwriting-studio-gpui-spike/`), tidak disertakan di PR Linux.

## Pertanyaan

Apakah Handwriting Studio untuk Linux sebaiknya ditulis ulang dengan
**Rust + GPUI** (framework Zed), alih-alih mem-port stack Python + pywebview GTK?

## Yang diuji

Spike kecil (bukan port) yang membuktikan bagian paling berisiko:

| Kapabilitas | Hasil |
|---|---|
| Window native GPUI di X11 | ✅ 1360×860, titlebar GNOME |
| Layout 3 kolom + toolbar | ✅ flexbox manual |
| Gambar halaman A4 (PNG dari engine Python) | ✅ setelah path aset dibuat relatif |
| Teks Latin + CJK (Noto Sans CJK) | ✅ |
| Klik tombol, ganti halaman, state async | ✅ (`Rendering…` → `Done`) |
| Build dari nol | ⚠️ 12 m 28 s (debug), 300+ crate |
| Ukuran binary debug | ⚠️ 449 MB |
| Startup (debug) | ~2,5 s sampai window ter-map |
| RSS (debug) | 144–181 MB |
| Text editor / IME | ❌ tidak diimplementasikan |
| PDF preview/export, Markdown/LaTeX | ❌ tidak ada di GPUI |

Lingkungan: Ubuntu 24.04.5, X11/GNOME, Intel + NVIDIA (Mesa llvmpipe),
Rust 1.96, GPUI 0.2.2. Renderer: Vulkan lavapipe (software).

## Temuan teknis

1. **GPUI 0.2.2 belum stabil.** API-nya bergerak mengikuti Zed; contoh di crate
   pun tidak selalu cocok dengan versi terbit.
2. **Tidak ada WebView.** `ui.html` (3.835 baris CSS/JS: toolbar, modal, slider,
   i18n, drag-drop, preview) harus dibangun ulang sebagai widget Rust.
3. **Text editor bukan bawaan.** Contoh `input.rs` di crate berisi ~600 baris
   implementasi manual (`EntityInputHandler`, shaping, seleksi, clipboard).
   IME CJK (penting untuk 繁體中文/简体中文) belum diverifikasi dan menjadi risiko
   terbesar.
4. **Tidak ada renderer PDF/Markdown/LaTeX.** Butuh FFI ke MuPDF/PDFium, atau
   menulis ulang `engine/` (6.369 baris Python: PyMuPDF, Pillow, numpy, scipy).
   Menjembatani lewat PyO3 tetap membawa runtime Python — menghilangkan alasan
   utama rewrite Rust.
5. **Build & distribusi berat.** Debug 449 MB. Perlu `libxkbcommon`, Vulkan
   (bisa lavapipe), dan penambalan dependency (`xattr` gagal compile dengan
   `libc` baru).
6. **Aset gambar**: path absolut dianggap URI oleh `img()` dan diarahkan ke HTTP
   client; harus path relatif + `AssetSource` sendiri.
7. **Window frameless**: GPUI punya `window.start_window_move()`, jadi drag
   toolbar mungkin; tapi titlebar/dekorasi Linux belum diuji.

## Estimasi biaya port penuh (solo)

| Bagian | Estimasi |
|---|---|
| Rebuild UI (layout, modal, i18n, drag-drop) | 2–4 minggu |
| Editor teks + seleksi + IME + undo | 2–4 minggu |
| Preview & export PDF (FFI) + patch sheet | 1–2 minggu |
| Bridge engine (PyO3) atau rewrite engine | 2–3 bulan |
| Packaging, test, polish | 2–3 minggu |
| **Total** | **±3–6 bulan**, risiko tinggi |

Bandingkan dengan port Python + GTK: **2–3 hari** karena engine dan UI dipakai ulang.

## Keputusan

1. **Port Linux v1 tetap memakai Python + pywebview GTK.** Ini yang akan
   dipaketkan (`.deb` + `install.sh`).
2. **GPUI tidak dipakai** untuk aplikasi ini. Bukan karena Rust buruk, tetapi
   karena GPUI tidak menyediakan WebView/editor/PDF dan ekosistemnya belum stabil.
3. Jika tujuan berikutnya adalah **belajar Rust**, lanjutkan spike sebagai
   proyek terpisah (mis. viewer A4 native), bukan sebagai jalur rilis.
4. Jika suatu saat butuh shell Rust untuk aplikasi ini, jalur yang lebih murah
   adalah **Tauri + sidecar Python** (reuse `ui.html`), bukan GPUI.

## Konsekuensi

- Tidak ada perubahan pada rencana port di PRD; spike ini menjadi bukti
  pendukung dan baseline performa.
- Kode spike diarsipkan di luar repo agar PR Linux tetap fokus; ADR ini
  menyimpan hasil dan alasannya.
- Release build tidak diselesaikan karena Rust ditolak; angka debug
  (12 m 28 s, 449 MB) sudah cukup untuk keputusan.

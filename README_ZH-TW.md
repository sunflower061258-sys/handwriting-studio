[English](README.md) | [繁體中文](README_ZH-TW.md)

# Handwriting Studio

**個人真實手寫筆跡仿寫與 A4 物理紙張排版工作室**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PyWebView](https://img.shields.io/badge/PyWebView-Edge%20WebView2%20%7C%20WKWebView-0A6CFF)](https://pywebview.flowrl.com/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-1D1D1F)](https://github.com/)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

Handwriting Studio 的核心用途是**高還原仿寫你自己的真實手寫筆跡**：將 AI 產生或手動編寫的 Markdown + LaTeX 內容，直接轉換為自然逼真的 A4 手寫筆記 PDF（支援橫線、空白與點陣紙張）。

---

## 效果一覽（文字 / 公式 → 你的真實手寫筆跡）

![Handwriting Studio 實戰效果：左側輸入 Markdown 與 LaTeX 公式，中央直接渲染為個人真實手寫筆跡 A4 頁面](docs/screenshots/hero-showcase.png)

*左側：貼入 Markdown 與 LaTeX 數學公式；中央：依 `sampling_template.pdf` 採集之個人筆跡所仿寫產生的 A4 手寫頁面。*

---

## 首次使用必看：3 步採集你的真實筆跡（務必完成）

> [!IMPORTANT]
> **為什麼第一次打開一定要先填 `sampling_template.pdf`？**
> 基於隱私保護，發佈壓縮包內不含開發者個人筆跡，預設僅提供內建向量字跡供體驗。要讓軟體真正**仿寫你自己的字跡**，首次使用請務必填寫 2 頁 **`sampling_template.pdf`**！

![首次啟動精靈與 2 頁空白手寫採樣範本](docs/screenshots/first-time-setup.png)

1. **先選語言，再取得範本**：首次啟動會自動彈出引導卡片，**第一步先選擇介面語言**（`English` / `繁體中文` / `简体中文`），接著即可一鍵開啟 **`sampling_template.pdf`**（壓縮包最外層根目錄也直接附帶此檔案，無需進子目錄翻找）。
2. **用深色筆書寫**：在 iPad（GoodNotes / Notability）、繪圖板或列印紙張上於青色框內自然書寫，務必保持頁面**四角黑色定位方塊**完整無遮擋。
3. **拖回視窗自動切片入庫**：將寫好的 2 頁 PDF（或頁面圖片）直接拖回引導視窗（或 **管理字跡 / Glyphs** 視窗），軟體會自動對齊、去格線並完成個人字庫建立。

---

## 核心特色與架構亮點

- **混合手寫字跡合成引擎（`engine/`）**：結合真實個人字跡 PNG 切片（`glyph_bank/`）、墨水粗細與傾斜度校正、形態學筆畫匹配，以及無字庫亦可開箱即用的向量筆畫渲染器（`mode='vector'`）。
- **零框架 Apple Atelier 原生介面（`ui.html` + `app_glass.py`）**：單檔無邊框三欄式工作區，在 Windows 使用 Edge WebView2、在 macOS 使用 Cocoa WKWebView；支援即時 A4 物理紙張預覽、毛玻璃透明度調整，以及英文 / 簡體中文 / 繁體中文即時切換。
- **完整數學與 Markdown 排版**：支援 `$...$`、`$$...$$`、`\(...\)`、`\[...\]`、`bmatrix` 矩陣、`align*` 對齊公式、Markdown 表格、題目標題（`Q1`–`Qn`）與 `[Blank N lines]` / `[留白 N 行]` 繪圖留白空間。
- **零設定缺字熱修補中心（Glyphs 視窗）**：自動掃描草稿中缺少的字元與數學符號，一鍵產生專屬 300-DPI 青色格線手寫採樣紙；使用 iPad 或紙筆書寫後，以滑鼠拖曳匯入即可透過四角定位點自動校正對齊並切片入庫。
- **隱私優先的打包設計**：所有發佈版壓縮包均透過自動化隱私稽核，絕不包含開發者的個人字跡資料；使用者的字跡庫與設定檔會持久化儲存在軟體同級 `user_data/`（Windows 綠色便攜模式）或 `~/Library/Application Support/HandwritingStudio/`（macOS）。

---

## 一般使用者快速開始

1. **下載應用程式**：前往本專案的 [GitHub Releases](../../releases) 頁面下載對應系統的發佈檔：
   - **Windows**：`HandwritingStudio_V2.4_Win64_Portable.zip`
   - **macOS（Apple Silicon / Intel）**：`HandwritingStudio_V2.4_macOS_arm64.zip` 或 `.dmg`
2. **解壓縮並啟動**：
   - **Windows**：請將整個壓縮包完整解壓縮至資料夾（切勿只拖出單一 `.exe` 執行），然後雙擊 `HandwritingStudio.exe`。
   - **macOS**：打開壓縮包或 `.dmg` 映像檔，將 `Handwriting Studio.app` 拖入「應用程式（Applications）」資料夾。
3. **完成 3 步筆跡採樣（強烈建議）**：
   - 啟動引導精靈後先選擇語言，開啟根目錄或精靈內的 `sampling_template.pdf` 寫滿一次，再拖回視窗即可切換為你的真實筆跡。
   - *（選用）* 若想先試玩介面與排版，也可先點擊「先用預設筆跡試用」，之後隨時透過頂部橫幅或 **管理字跡** 回來匯入。

> [!IMPORTANT]
> **Windows SmartScreen 藍框攔截放行提示**：由於開源免費軟體未使用付費商業憑證簽章，Windows 可能會跳出「Windows 已保護您的電腦」警示。請點擊視窗中的 **「其他資訊」** → **「仍要執行」** 即可正常啟動。
>
> **macOS Gatekeeper 安全性放行提示**：首次開啟未簽章的 `.app` 時，請在 Finder 對 `Handwriting Studio.app` 按滑鼠右鍵（或按住 Control 鍵點擊）選擇 **「打開」**，或在終端機執行 `xattr -cr "/Applications/Handwriting Studio.app"`。

---

## 開發者本機執行與打包指南

### 從原始碼啟動

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe app_glass.py
```

```bash
# macOS (Terminal)
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-desktop.txt
python3 app_glass.py
```

（若需相容舊版 `PySide6-Essentials` 工具，可改為安裝 `-r requirements.txt`。）

### 本機打包獨立發佈版

```powershell
# Windows 便攜版（--onedir + 自動隱私稽核 + ZIP 封裝）
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\build_release.bat
```

```bash
# macOS 應用程式套件（.app + 自動隱私稽核 + .zip + .dmg）
python3 -m pip install -r requirements-desktop.txt pyinstaller
chmod +x build_release_macos.sh
./build_release_macos.sh
```

推送版本標籤（例如 `v2.3.1`）或在 GitHub Actions 手動觸發 **Build Dual-Platform Releases**（`.github/workflows/release.yml`），即可同時於雲端自動建置 Windows 與 macOS 雙平台發佈檔。

---

## 專案目錄結構

```text
handwriting-studio/
├── app_glass.py                # 跨平台 pywebview 桌面應用程式進入點
├── ui.html                     # 零框架三欄式 Apple Atelier 前端介面
├── runtime_paths.py            # 開發態 / 打包凍結態資源與使用者資料路徑解析器
├── generate_template.py        # 300-DPI A4 手寫字跡採樣表產生器
├── extract_glyphs.py           # 四角定位對齊裁切與墨水特徵分析器
├── requirements.txt            # 完整 Python 依賴清單
├── requirements-desktop.txt    # 精簡跨平台桌面版依賴清單
├── HandwritingStudio.spec      # Windows 與 macOS 共用 PyInstaller 打包設定檔
├── build_release.bat           # Windows 便攜版一鍵建置與隱私稽核腳本
├── build_release_macos.sh      # macOS .app / .zip / .dmg 一鍵建置與稽核腳本
├── installer.iss               # 選用 Inno Setup 6 Windows 安裝程式腳本
├── sampling_template.pdf       # 空白雙頁 A4 字跡採樣範本
├── patch_template.pdf          # 空白單頁 40 格缺字修補範本
├── template_layout.json        # 標準範本座標與基線中繼資料
├── assets/                     # 多尺寸應用程式圖示（app_icon.ico / .png）
├── samples/                    # 內建 Markdown + LaTeX 範例筆記
├── docs/screenshots/           # README 展示截圖目錄
├── release/                    # Windows 與 macOS 便攜版純文字說明檔
├── engine/                     # Markdown / LaTeX 解析器、字跡庫與筆跡合成引擎
├── tests/                      # 自動化單元測試集
└── .github/workflows/          # GitHub Actions 雙平台自動建置流程
```

---

## 授權條款

本專案採用 **GNU General Public License v3.0 (GPL-3.0)** 開源授權，完整條文請見 [LICENSE](LICENSE)。

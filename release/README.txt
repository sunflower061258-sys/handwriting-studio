Handwriting Studio V2.1 (Windows Portable) - User Guide
========================================================

1. Quick Start
- Extract the ENTIRE ZIP archive into a normal local folder before launching (do not run directly inside Windows Explorer's ZIP preview).
- Double-click HandwritingStudio.exe to launch (no Python installation required).
- Shortcut: Paste or type your solution in the left Source Text pane and press Ctrl + Enter to render the handwritten A4 preview.

2. System Requirements
- OS: Windows 10 or Windows 11 (64-bit).
- Runtime: Microsoft Edge WebView2 Runtime (pre-installed on Windows 11; on older Windows 10 systems, install the Microsoft Edge WebView2 Evergreen Bootstrapper if prompted).

3. Data Storage (Portable + Automatic Fallback)
- By default (when extracted to a writable folder such as Desktop or D:\), your personal glyph slices, settings, and preview cache are stored in the adjacent user_data\ folder so the entire app folder stays portable.
- If placed in a read-only location (e.g., C:\Program Files), data is automatically saved to %APPDATA%\HandwritingStudio instead.

4. First-Time Setup & Personal Handwriting Capture
- Out-of-the-Box Mode: Personal author handwriting is excluded from this distribution. You can generate and export clean vector-handwritten PDFs immediately upon first launch.
- Capturing Your Own Handwriting (Zero-Config Flow):
  1. Paste an assignment in the editor (or click Sample) and click Glyphs in the right-side inspector.
  2. Select missing tokens or type custom symbols/words, then click Generate Custom Patch PDF.
  3. Fill inside the cyan boxes using dark ink on an iPad (GoodNotes / Notability), drawing tablet, or printed paper while keeping the 4 black corner alignment squares intact.
  4. Drag and drop the filled PDF or page images onto the right card inside the Glyphs modal to slice and import automatically.
- Blank full-alphabet templates are also included under templates\sampling_template.pdf and templates\patch_template.pdf.

5. Windows SmartScreen Notice
- Because this portable build is unsigned, Windows Defender SmartScreen may show "Windows protected your PC" on first launch.
- Click "More info" and then "Run anyway" to start the application.

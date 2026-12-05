Handwriting Studio V2.4 (Windows Portable) - User Guide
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

4. First-Time Setup & Personal Handwriting Capture (3 Steps)
- Out-of-the-Box Mode: Personal author handwriting is excluded from this distribution. On first launch, a Setup Wizard guides you to choose your language and capture your own handwriting. You can also try the built-in vector ink immediately.
- Capturing Your Own Handwriting (Starter 2-Page Template):
  1. Open sampling_template.pdf right in this root folder (or click "Open Template PDF" inside the Setup Wizard / Glyphs modal).
  2. Write cleanly inside the cyan boxes using dark ink on an iPad (GoodNotes / Notability), tablet, or printed paper while keeping the 4 black corner alignment squares uncovered.
  3. Drag and drop the filled 2-page PDF or page images back into the Setup Wizard (or click "Import Filled 2-Page PDF" inside Glyphs).
- For missing symbols later, open Glyphs in the right inspector to generate and import custom patch sheets (additional blank sheets are also under templates\).

5. Windows SmartScreen Notice
- Because this portable build is unsigned, Windows Defender SmartScreen may show "Windows protected your PC" on first launch.
- Click "More info" and then "Run anyway" to start the application.

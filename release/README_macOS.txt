========================================================================
  Handwriting Studio V2.4 - macOS Edition
========================================================================

1. Installation
---------------
- Open the downloaded DMG or ZIP archive.
- Drag "Handwriting Studio.app" into your /Applications folder
  (or keep it in any writable Applications / Desktop folder).
- Blank 2-page sampling_template.pdf is included right beside the app
  (and also under templates/ and inside the app's First-Time Setup Wizard).

2. First Launch & macOS Gatekeeper Notice
-----------------------------------------
Because this open-source build is not notarized with a paid Apple
Developer ID certificate, macOS Gatekeeper may show a warning such as:
  "Handwriting Studio.app cannot be opened because the developer cannot
   be verified" or "...is damaged and can't be opened".

To allow the app cleanly:
- Option A (Finder): Right-click (Control-click) "Handwriting Studio.app",
  choose "Open", then click "Open" in the confirmation dialog.
- Option B (System Settings): Open System Settings -> Privacy & Security,
  scroll down to Security, and click "Open Anyway".
- Option C (Terminal, if needed for unsigned quarantine attributes):
    xattr -cr "/Applications/Handwriting Studio.app"

3. Where Your Handwriting Data & Settings Are Stored
----------------------------------------------------
This package does NOT contain anyone else's personal handwriting.
Your glyph bank, ink profile, app settings, and preview cache are stored
persistently outside the .app bundle in:
  ~/Library/Application Support/HandwritingStudio/

Replacing or upgrading Handwriting Studio.app will keep your personal
handwriting data intact.

4. Quick Start: Importing Your Own Handwriting (3 Steps)
--------------------------------------------------------
Step 1: Launch Handwriting Studio. On first launch, choose your language in
        the Setup Wizard (or try built-in vector ink first).
Step 2: Open sampling_template.pdf (right beside the app or via the wizard),
        write your own glyphs in dark ink inside the cyan boxes (keep the 4
        black corner alignment squares uncovered), and export as PDF/PNG.
Step 3: Drag and drop the filled 2-page sheet back into the Setup Wizard or
        Glyphs modal. Your slices and ink profile are saved automatically in
        ~/Library/Application Support/HandwritingStudio/.

Tip: Press Command+Enter to render a preview and Command+Scroll to zoom.

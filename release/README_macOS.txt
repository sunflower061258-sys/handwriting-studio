========================================================================
  Handwriting Studio V2.1 - macOS Edition
========================================================================

1. Installation
---------------
- Open the downloaded DMG or ZIP archive.
- Drag "Handwriting Studio.app" into your /Applications folder
  (or keep it in any writable Applications / Desktop folder).
- Blank sampling sheets are included in the "templates" folder alongside
  the app (also downloadable inside the app via the Glyphs modal).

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

4. Quick Start: Importing Your Own Handwriting
----------------------------------------------
Step 1: Launch Handwriting Studio. Out of the box, the built-in vector
        engine already renders clean handwritten A4 PDFs.
Step 2: Open the "Glyphs" modal inside the app (or open
        templates/sampling_template.pdf), write your own glyphs in dark
        ink inside the cyan boxes (keep the 4 black corner squares clean),
        and export as PDF/PNG.
Step 3: Drag and drop the filled sheet into the Glyphs modal. Slices and
        your ink profile are saved automatically in Application Support.

Tip: Press Command+Enter to render a preview and Command+Scroll to zoom.

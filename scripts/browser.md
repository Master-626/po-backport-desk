# Reproduce the browser tour

Use a **new demo workspace**: the browser test intentionally saves review decisions and creates a named handoff. It does not operate on arbitrary catalogs.

1. Install PO Backport Desk (see the repository README). Run `python -m po_backport_desk -w ./proof-demo demo`.
2. In one terminal run `python -m po_backport_desk -w ./proof-demo serve --port 8766`. Leave it running.
3. In another terminal, at the repository root, install the optional capture tools: `npm install --no-save --package-lock=false playwright-core@1.63.0` and `npx playwright-core install chromium`.
4. Run `node scripts/browser.cjs http://127.0.0.1:8766 ./proof-evidence`. The script produces screenshots and a JSON evidence file, including the downloaded artifact checksums. Run with a fresh workspace and fresh evidence directory each time.

To use an existing Chrome instead, point `CHROME_PATH` to its executable. To save raw video as well, install the optional recorder with `npx playwright-core install ffmpeg` and set `RECORD_VIDEO=1`. Neither Node nor a browser automation package is needed to use the workbench normally.

# Browser smoke test (optional)

From the extracted project directory, use a Python environment with Playwright:

```sh
python -m pip install playwright
python -m playwright install chromium
python web/tests/smoke.py
```

If testing with an already installed compatible Chromium or Chrome Headless Shell, set `BOBBY_TEST_CHROMIUM` to its executable path instead of downloading Chromium. Nothing here is required to open `web/index.html` normally.

Set `BOBBY_TEST_PAGE` to a local HTML file to run the same checks against the generated single-file preview instead of `web/index.html`.

The test opens `file://` in a fresh offline browser context with synthetic data. It checks desktop and 375 px layouts, keyboard navigation, evidence jumps, explicit unknowns, the three utility stages, and names-only/byte-deduplicated real-file inventory. It does not exercise native file dialogs, check assistive technology, parse any demos, or benchmark a replay engine.

Manual alternative: open `web/index.html`, choose **Use synthetic sample**, then **Confirm & Scout**. Verify that two of four samples share a setup and that one is unknown. Open the flash evidence (bought and carried, not thrown), then select another round. Verify the replay changes within the same page. Select local files and confirm that Scout is then disabled and no demo parsing is claimed.

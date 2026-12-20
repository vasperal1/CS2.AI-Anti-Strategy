# Advanced Windows setup without the launcher

Use the [normal start guide](../START-HERE.md) unless you intentionally want to manage Python yourself and your device allows this path. This is a separate developer/test route, not a way to bypass an unsigned-software block.

1. Extract the whole ZIP. If your approved Windows environment doesn't already include it, install [64-bit Python 3.12 with the Windows Python Launcher](https://www.python.org/downloads/windows/).
2. Run the development script **Start-CS2.AI.cmd** from the extracted folder. It creates a virtual environment next to the project and installs the pinned packages on first run. Subsequent runs reuse that environment.
3. Read the local address printed in the command window. With the supplied script, open http://127.0.0.1:8765 in a browser on the same computer. Don't publish or forward the port.
4. Use the individual-file or session-folder picker. This route doesn't open an authenticated remembered-folder session.
5. Close the command window when finished.

If Python isn't found, confirm that the Python Launcher resolves 64-bit Python 3.12. For an unavailable port, close a previous CS2.AI window. For dependency errors, use the approved Python version and package-index access. Do not disable device protections or remove your demo library.

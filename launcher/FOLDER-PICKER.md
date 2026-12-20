# CS2.AI 5.2 — native Windows local demo folder

The desktop preview integrates the native folder picker in the standalone app window. Build from the pinned [desktop launcher instructions](BUILD.md); this document is the pending native Windows checklist, not a claim that the test passed.

| Launcher boundary | Exact contract |
| --- | --- |
| Picker subprocess | Python starts the absolute path in `BOBBY_PICKER_EXE` with the sole argument `--bobby-choose-folder`. No path is accepted in argv or as input on stdin. The picker is owned by the matching desktop launcher's PID, not another preview window; clicking Cancel returns no path. Use a finite timeout; Windows displays a native modal folder picker. The chooser does not start the application or install dependencies. |
| Picker result | One UTF-8 JSON object on stdout: `{"status":"selected","path":"C:\\…"}` or `{"status":"cancelled"}`. Turn nonzero exit into a generic path-free UI error. The selected path is passed privately to the backend, not returned through HTTP. |
| Local library | `BOBBY_LIBRARY_DB` names `%LOCALAPPDATA%\BobbyScout\library.sqlite3`. The path is stable across extracted folders; the individual launcher path and session token are not. The backend owns persistence, indexed scans and confirmed Scout jobs. The launcher never scans or parses a demo. `BOBBY_LIBRARY_CONFIG` continues to identify Batch 5's legacy remembered-folder JSON for compatibility. |
| Picker owner | `BOBBY_LIBRARY_OWNER_PID` is set by the launcher, not browser input. The server forwards it only to the picker process. The picker binds only a `BobbyScoutDesktopW1` top-level window matching this PID. A missing owner leaves an unowned native dialog, never a made-up selection. |
| Local session | `BOBBY_LIBRARY_TOKEN` is 32 random bytes rendered in hex and generated after runtime setup. The embedded app view gets it only in the `#bobby_token=…` fragment of the verified ephemeral loopback URL. The UI strips the fragment, sends it as `X-Bobby-Library-Token`, and never puts the token or the absolute path in logs or an API response. Exact Host and Origin checks are still required. |
| Fallback | No silent picker or stored-root access from the manual Python launcher. If the embedded view fails, the launcher stops the parser and displays an error. It does not open a browser, print a session URL or fall back to an external window. |

Sources: Microsoft [IFileOpenDialog](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-ifileopendialog),
[options](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/ne-shobjidl_core-_fileopendialogoptions),
and [filesystem path display mode](https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/ne-shobjidl_core-sigdn).

## Clean Windows manual smoke test

On actual Windows use a **new extracted preview**, a clean disposable user profile when possible, and disposable **copies** of two authorized real demos. Never test removal or replacement on originals. A cross-build or mocked chooser is not native acceptance.

For isolated testing on the same machine, set `LOCALAPPDATA` **only in the test launcher's child process environment** to a new private directory. This isolates the folder database, WebView profile, and runtime without touching the user's real settings. Never change the system environment. Either follow the new-profile setup or, if a verified local runtime is already installed, copy only its `runtime/<key24>/installed.sha256` and entire sibling `venv/` tree under the same relative `BobbyScout/` path in the test profile. Use the existing valid marker (v2 `33d4ca1f164ff582ae8e5f8c` or legacy v1 `19b83a48213e8316f501144e` for the current pins); do not create a marker by hand. Since Windows venvs can refer to the original base interpreter, retain read access to it, and first verify the **copied** interpreter can execute `-B -I -c "import sqlite3, demoparser2, zstandard"`. If that fails, use normal setup in a different fresh test profile. Do not copy the user's database, chosen-folder settings, WebView data, or any unrelated files.

1. Start `Start CS2.AI.exe`. Confirm a CS2.AI window opens without an external browser.
2. Click **Choose demo folder**. Confirm a native **CS2.AI — Choose demo folder** dialog with **Choose folder**, not an Upload confirmation. Cancel: no folder change and no parse. Select the demo folder: its inventory appears, with no parse and no extra remember checkbox. Verify the dialog does not open underneath the workbench.
3. Scout just one real demo. Record a replay round and tick, close the entire application and reopen. The same folder and statuses return. **Open** restores the saved moment with zero parser calls; the other demo remains **Not analyzed**.
4. Check **Open** after renaming a disposable source file. Replace the other analyzed-path test copy with different bytes and check **Changed / Re-scout**. Restart from a new extraction of the same release and verify the same local library. No original recording or old preview is touched.
5. Check folder switches, an unavailable location and cancelled picker. Existing saved analyses must remain. Check separate instances from different extraction directories do not attach modal pickers to each other's desktop window.
6. Verify database-only cleanup and optimization in the Storage panel independently, including that a reference on a detached drive protects a saved analysis.

If the dialog never becomes visible, wait for the timeout or cancel it. Do not substitute a default path.

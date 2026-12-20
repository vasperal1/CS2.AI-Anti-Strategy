# CS2.AI Windows desktop preview build

This package starts the Win32 CS2.AI window. It opens no browser. The
HTML interface runs inside the installed Microsoft Edge WebView2 Evergreen
Runtime; the checked SDK x64 loader is in this launcher folder, pinned by
SHA-256. It is not the WebView2 runtime or an installer.

Use Go 1.27.5, verified against the [official SDK archive](https://go.dev/dl/).
Module integrity is locked by go.sum. Build from this directory as follows:

    digest=$(sha256sum ../requirements-beta.txt | cut -d ' ' -f 1)
    CGO_ENABLED=0 GOOS=windows GOARCH=amd64 GOTOOLCHAIN=local \
      go build -buildvcs=false -mod=readonly -trimpath \
      -ldflags "-H=windowsgui -s -w -X main.requirementsSHA=$digest" \
      -o 'Start CS2.AI.exe' .

The checked `icon_windows_amd64.syso` embeds the official multi-size badge
(`cs2ai-dark-badge.ico`) and the Windows file/product version. If either
resource input changes, regenerate the x64 object before building:

    go install github.com/tc-hib/go-winres@v0.3.3
    go-winres make --in icon-resource.json --arch amd64 --out icon

The generator is a build tool only. The Windows launcher loads the icons from
its executable module, not the working directory, and sends
[WM_SETICON](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-seticon)
before showing the workbench. On Windows, use a fresh extraction to check the
Explorer icon and file Properties, plus the running taskbar and Alt+Tab icon.

Windows-only executable validation is still required. The package script
now refuses the old browser launcher and verifies the GUI PE, app edition,
requirements digest and correct Microsoft loader bytes. Do not bundle caches,
installer downloads, demo bytes or private verification outputs.

The launcher uses the [official Astral uv Windows x64 release](https://github.com/astral-sh/uv/releases/tag/0.13.17).
The pinned ZIP is uv-x86_64-pc-windows-msvc.zip; SHA-256:
36f0b1614657755db8782842a627bc56f293a6275cfc5d14fa2d62b215646a55

The test suite can verify that official ZIP without executing it: set
BOBBY_TEST_UV_ZIP to the path of a downloaded copy. Future version bumps must
update the launcher URL and SHA together. The executable embeds the hash of
requirements-beta.txt; changes to the requirements require a rebuild.

A valid x86-64 PE header, build, and Linux unit tests do not certify Windows
execution. The clean Windows test must confirm first-run consent, a successful
runtime download, a complete local demo import, reuse without another install,
and any unsigned-app warnings. No authenticode signature is asserted.

The native loading canvas and its label follow the workbench colors, deferring
to Windows in High Contrast. The documented process-local
[WebView2 default background](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2controller2)
is transparent before the renderer starts, so it composites onto that client
background. Existing host color preferences are respected. Navigation and
resource guards still run before display. To validate the visual timing,
launch the exact ZIP on Windows under normal and High Contrast themes.

The fixed application zoom is separate from Windows monitor DPI. The launcher
uses the controller's 100% zoom property and change event, the base settings'
zoom controls, and the pinch setting only if WebView2 reports the supported
Settings5 interface. ABI slots and IIDs were checked against the
[Microsoft WebView2 1.0.4258.31 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4258.31).
Native acceptance should verify Ctrl+wheel, Ctrl+plus/minus/zero and touchpad
pinch don't change the scale, then check wheel scrolling and mouse side-button
navigation still work. Verify monitor DPI remains independent.

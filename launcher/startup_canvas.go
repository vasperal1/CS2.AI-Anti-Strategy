package main

import "os"

const (
	// The active workbench --bg and --ink, converted to Win32 COLORREF.
	workbenchBackground uint32 = 0x000b0909
	workbenchForeground uint32 = 0x00fafafa
	webViewCanvasEnv           = "WEBVIEW2_DEFAULT_BACKGROUND_COLOR"
)

// High Contrast (and an unknown setting) belongs to Windows.
func customStartupPalette(known, contrast bool) bool { return known && !contrast }

// WebView2 reads this documented AARRGGBB option when it creates the browser
// environment, before the controller is available. Transparent means the
// native client supplies the canvas, including the user's High Contrast color.
// This only affects this process and the subsequent WebView2 environment.
// Never replace an inherited value; never persist a user or system setting.
func prepareWebViewCanvas() func() {
	if _, present := os.LookupEnv(webViewCanvasEnv); present {
		return func() {}
	}
	if err := os.Setenv(webViewCanvasEnv, "00000000"); err != nil {
		return func() {}
	}
	return func() {
		if os.Getenv(webViewCanvasEnv) == "00000000" {
			_ = os.Unsetenv(webViewCanvasEnv)
		}
	}
}

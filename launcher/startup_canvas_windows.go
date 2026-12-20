//go:build windows && amd64

package main

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	wmEraseBackground = 0x0014
	wmCtlColorStatic  = 0x0138
	dcBrush           = 18
	clrInvalid        = 0xffffffff
)

var (
	canvasGDI               = windows.NewLazySystemDLL("gdi32.dll")
	getStockObject          = canvasGDI.NewProc("GetStockObject")
	setDCBrushColor         = canvasGDI.NewProc("SetDCBrushColor")
	setCanvasTextColor      = canvasGDI.NewProc("SetTextColor")
	setCanvasTextBackground = canvasGDI.NewProc("SetBkColor")
	fillCanvasRect          = user32.NewProc("FillRect")
)

// Handle only the client canvas and its native STATIC loading label. The
// fallback window-class brush is COLOR_WINDOW+1, so DefWindowProc uses the
// system palette if color detection or DC setup fails. DC_BRUSH is borrowed;
// no persistent GDI objects are created or freed.
func startupCanvasMessage(hwnd uintptr, msg uint32, dc uintptr) (uintptr, bool) {
	if (msg != wmEraseBackground && msg != wmCtlColorStatic) || dc == 0 {
		return 0, false
	}
	known, contrast := systemHighContrast()
	if !customStartupPalette(known, contrast) {
		return 0, false
	}
	brush, _, _ := getStockObject.Call(dcBrush)
	if brush == 0 {
		return 0, false
	}
	if color, _, _ := setDCBrushColor.Call(dc, uintptr(workbenchBackground)); uint32(color) == clrInvalid {
		return 0, false
	}
	if msg == wmCtlColorStatic {
		setCanvasTextBackground.Call(dc, uintptr(workbenchBackground))
		setCanvasTextColor.Call(dc, uintptr(workbenchForeground))
		return brush, true
	}
	var bounds winRect
	if ok, _, _ := getClientRect.Call(hwnd, uintptr(unsafe.Pointer(&bounds))); ok != 0 {
		if painted, _, _ := fillCanvasRect.Call(dc, uintptr(unsafe.Pointer(&bounds)), brush); painted != 0 {
			return 1, true
		}
	}
	return 0, false
}

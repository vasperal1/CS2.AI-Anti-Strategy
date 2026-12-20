//go:build windows && amd64

package main

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	spiGetHighContrast = 0x0042
	hcfHighContrastOn  = 0x0001
)

var (
	setDWMWindowAttribute = windows.NewLazySystemDLL("dwmapi.dll").NewProc("DwmSetWindowAttribute")
	readSystemParameters  = user32.NewProc("SystemParametersInfoW")
)

type highContrastW struct {
	size, flags uint32
	scheme      uintptr
}

func systemHighContrast() (known, enabled bool) {
	if err := readSystemParameters.Find(); err != nil {
		return false, false
	}
	var contrast highContrastW
	contrast.size = uint32(unsafe.Sizeof(contrast))
	ok, _, _ := readSystemParameters.Call(spiGetHighContrast, uintptr(contrast.size), uintptr(unsafe.Pointer(&contrast)), 0)
	return ok != 0, ok != 0 && contrast.flags&hcfHighContrastOn != 0
}

func tryDWMWindowAttribute(hwnd uintptr, attribute uint32, value uint32) bool {
	if err := setDWMWindowAttribute.Find(); err != nil {
		return false
	}
	// Both the Win32 BOOL and COLORREF for these attributes occupy four bytes.
	result, _, _ := setDWMWindowAttribute.Call(hwnd, uintptr(attribute), uintptr(unsafe.Pointer(&value)), unsafe.Sizeof(value))
	return !failed(result)
}

func (s *windowState) refreshTitleBar() {
	known, enabled := systemHighContrast()
	s.titleBar.refresh(s.hwnd, known, enabled, tryDWMWindowAttribute)
}

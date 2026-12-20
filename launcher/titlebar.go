package main

const (
	dwmUseImmersiveDarkMode uint32 = 20
	dwmCaptionColor         uint32 = 35
	dwmTextColor            uint32 = 36
	dwmColorDefault         uint32 = 0xffffffff
)

type windowDWMAttribute func(hwnd uintptr, attribute uint32, value uint32) bool

// COLORREF stores red in the low byte, then green, then blue, with no alpha.
func colorref(red, green, blue uint8) uint32 {
	return uint32(red) | uint32(green)<<8 | uint32(blue)<<16
}

// Track only attributes this app successfully set. Windows always provides
// the window frame and system buttons; no style or system preference changes.
type nativeTitleBar struct {
	immersive, caption, text bool
}

func (s *nativeTitleBar) refresh(hwnd uintptr, contrastKnown, highContrast bool, apply windowDWMAttribute) {
	if hwnd == 0 || apply == nil {
		return
	}
	if !contrastKnown || highContrast {
		// Also restore default colors if High Contrast was enabled after launch.
		if s.text && apply(hwnd, dwmTextColor, dwmColorDefault) {
			s.text = false
		}
		if s.caption && apply(hwnd, dwmCaptionColor, dwmColorDefault) {
			s.caption = false
		}
		if s.immersive && apply(hwnd, dwmUseImmersiveDarkMode, 0) {
			s.immersive = false
		}
		return
	}
	if !s.immersive {
		s.immersive = apply(hwnd, dwmUseImmersiveDarkMode, 1)
	}
	// The documented explicit colors are supported on Windows 11. On older
	// Windows, a rejected caption write leaves the system/immersive frame alone.
	if !s.caption {
		s.caption = apply(hwnd, dwmCaptionColor, colorref(0x09, 0x09, 0x0b))
	}
	if !s.caption || s.text {
		return
	}
	s.text = apply(hwnd, dwmTextColor, colorref(0xfa, 0xfa, 0xfa))
	// Never knowingly leave a dark caption with unknown text contrast.
	if !s.text && apply(hwnd, dwmCaptionColor, dwmColorDefault) {
		s.caption = false
	}
}

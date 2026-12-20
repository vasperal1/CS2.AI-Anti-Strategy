//go:build windows && amd64

package main

const (
	appIconResource = 1 // RT_GROUP_ICON ordinal in icon-resource.json
	wmSetIcon       = 0x0080
	iconSmall       = 0
	iconBig         = 1
	imageIcon       = 1
	smCXIcon        = 11
	smCYIcon        = 12
	smCXSMIcon      = 49
	smCYSMIcon      = 50
)

var (
	loadImageW       = user32.NewProc("LoadImageW")
	getSystemMetrics = user32.NewProc("GetSystemMetrics")
	sendMessageW     = user32.NewProc("SendMessageW")
	destroyIcon      = user32.NewProc("DestroyIcon")
)

type desktopWindowIcons struct{ large, small uintptr }

func loadWindowIcon(module, mx, my, fallback uintptr) uintptr {
	x, _, _ := getSystemMetrics.Call(mx)
	y, _, _ := getSystemMetrics.Call(my)
	if x == 0 || y == 0 {
		x, y = fallback, fallback
	}
	// Ordinal 1 is MAKEINTRESOURCE(1). No LR_LOADFROMFILE or LR_SHARED:
	// the source is our executable and each returned HICON is ours to free.
	h, _, _ := loadImageW.Call(module, appIconResource, imageIcon, x, y, 0)
	return h
}

func attachWindowIcons(hwnd, module uintptr) desktopWindowIcons {
	if hwnd == 0 || module == 0 {
		return desktopWindowIcons{}
	}
	v := desktopWindowIcons{
		large: loadWindowIcon(module, smCXIcon, smCYIcon, 32),
		small: loadWindowIcon(module, smCXSMIcon, smCYSMIcon, 16),
	}
	if v.large != 0 {
		sendMessageW.Call(hwnd, wmSetIcon, iconBig, v.large)
	}
	if v.small != 0 {
		sendMessageW.Call(hwnd, wmSetIcon, iconSmall, v.small)
	}
	return v
}

// Call after the window has been destroyed, so it can't draw a freed HICON.
func (v desktopWindowIcons) release() {
	if v.large != 0 {
		destroyIcon.Call(v.large)
	}
	if v.small != 0 && v.small != v.large {
		destroyIcon.Call(v.small)
	}
}

//go:build windows && amd64

package main

import (
	"runtime"
	"testing"
	"unsafe"
)

func TestBrandedIconsLoadIntoWindowFromExecutable(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()

	module, _, _ := moduleHandle.Call(0)
	class, title := wide("STATIC"), wide("CS2.AI icon test")
	hwnd, _, err := createWindow.Call(0, uintptr(unsafe.Pointer(class)), uintptr(unsafe.Pointer(title)), wsOverlappedWindow,
		0, 0, 120, 60, 0, 0, module, 0)
	if hwnd == 0 {
		t.Fatalf("could not create hidden icon test window: %v", err)
	}
	icons := attachWindowIcons(hwnd, module)
	defer icons.release()
	defer destroyWindow.Call(hwnd)
	if icons.large == 0 || icons.small == 0 {
		t.Fatal("the executable's large and small app icons did not load")
	}
	const wmGetIcon = 0x007f
	large, _, _ := sendMessageW.Call(hwnd, wmGetIcon, iconBig, 0)
	small, _, _ := sendMessageW.Call(hwnd, wmGetIcon, iconSmall, 0)
	if large != icons.large || small != icons.small {
		t.Fatal("the hidden window did not retain both app icon sizes")
	}
}

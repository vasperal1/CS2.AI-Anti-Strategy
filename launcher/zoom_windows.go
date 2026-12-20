//go:build windows && amd64

package main

import (
	"math"
	"unsafe"

	"golang.org/x/sys/windows"
)

const desktopZoomFactor = 1.0

// Zoom settings are optional UI controls, not navigation/security guards.
// Apply both before navigating because pinch and wheel controls take effect on
// the next page. Neither control disables ordinary scroll or navigation keys.
func disableWebViewUserZoom(settings uintptr) {
	if settings == 0 {
		return
	}
	_ = slot(settings, slotSettingsputIsZoomControlEnabled, 0)
	iid, err := windows.GUIDFromString(iidSettings5)
	if err != nil {
		return
	}
	var settings5 uintptr
	if r := slot(settings, 0, uintptr(unsafe.Pointer(&iid)), uintptr(unsafe.Pointer(&settings5))); failed(r) || settings5 == 0 {
		return
	}
	defer slot(settings5, 2)
	_ = slot(settings5, slotSettings5putIsPinchZoomEnabled, 0)
}

// These methods run on the controller's STA, like the other WebView2 callbacks.
// Programmatic changes normally don't reenter the event, but guard against it.
type nativeZoomLock struct {
	token     int64
	watching  bool
	resetting bool
}

func putDefaultZoom(controller uintptr) {
	// Go's Windows amd64 SyscallN mirrors the second argument into XMM1,
	// which is where the COM ABI expects this double.
	_ = slot(controller, slotControllerputZoomFactor, uintptr(math.Float64bits(desktopZoomFactor)))
}

func (z *nativeZoomLock) attach(controller uintptr) {
	if controller == 0 {
		return
	}
	putDefaultZoom(controller)
	h := makeBridge[zoomTag](func(sender, _ uintptr) uintptr {
		if z.watching && sender != 0 {
			z.restore(sender)
		}
		return 0
	})
	defer h.Close()
	if r := slot(controller, slotControlleraddZoomFactorChanged, h.Ref(), uintptr(unsafe.Pointer(&z.token))); !failed(r) {
		z.watching = true
	}
}

func (z *nativeZoomLock) restore(controller uintptr) {
	if z.resetting {
		return
	}
	var factor float64
	if r := slot(controller, slotControllergetZoomFactor, uintptr(unsafe.Pointer(&factor))); failed(r) || factor == desktopZoomFactor {
		return
	}
	z.resetting = true
	putDefaultZoom(controller)
	z.resetting = false
}

func (z *nativeZoomLock) detach(controller uintptr) {
	if !z.watching {
		return
	}
	z.watching = false
	_ = slot(controller, slotControllerremoveZoomFactorChanged, uintptr(z.token))
	z.token = 0
}

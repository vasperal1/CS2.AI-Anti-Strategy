//go:build windows && amd64

package main

import (
	"math"
	"runtime"
	"syscall"
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

// In-memory COM stand-ins exercise only the zoom calls. They are not a
// substitute for a live WebView2/physical-input smoke test.
type zoomFakeCOM struct{ vtbl *[31]uintptr }

func (f *zoomFakeCOM) address() uintptr { return uintptr(unsafe.Pointer(f)) }

func TestWebViewPinchSettingIsQueriedBeforeUse(t *testing.T) {
	iid5, err := windows.GUIDFromString(iidSettings5)
	if err != nil {
		t.Fatal(err)
	}
	for _, supported := range []bool{false, true} {
		base := &zoomFakeCOM{new([31]uintptr)}
		ext := &zoomFakeCOM{new([31]uintptr)}
		var disabled, pinchDisabled, released int
		base.vtbl[slotSettingsputIsZoomControlEnabled] = syscall.NewCallback(func(this, value uintptr) uintptr {
			if this == base.address() && value == 0 {
				disabled++
			}
			return 0
		})
		base.vtbl[0] = syscall.NewCallback(func(this, iid, out uintptr) uintptr {
			if !supported || this != base.address() || *(*windows.GUID)(unsafe.Pointer(iid)) != iid5 {
				return uintptr(windows.E_NOINTERFACE)
			}
			*(*uintptr)(unsafe.Pointer(out)) = ext.address()
			return 0
		})
		ext.vtbl[slotSettings5putIsPinchZoomEnabled] = syscall.NewCallback(func(this, value uintptr) uintptr {
			if this == ext.address() && value == 0 {
				pinchDisabled++
			}
			return 0
		})
		ext.vtbl[2] = syscall.NewCallback(func(this uintptr) uintptr {
			if this == ext.address() {
				released++
			}
			return 0
		})
		disableWebViewUserZoom(base.address())
		wantPinch := 0
		if supported {
			wantPinch = 1
		}
		if disabled != 1 || pinchDisabled != wantPinch || released != wantPinch {
			t.Fatalf("supported=%v: zoom disables=%d, pinch disables=%d, extension releases=%d", supported, disabled, pinchDisabled, released)
		}
		runtime.KeepAlive(base)
		runtime.KeepAlive(ext)
	}
}

func TestWebViewZoomRestoresOnlyWhenChangedAndUnsubscribes(t *testing.T) {
	ctrl := &zoomFakeCOM{new([31]uintptr)}
	zoom, writes := 1.25, 0
	var callback, removed uintptr
	const token = 78
	ctrl.vtbl[slotControllerputZoomFactor] = syscall.NewCallback(func(this, doubleBits uintptr) uintptr {
		if this == ctrl.address() {
			zoom = math.Float64frombits(uint64(doubleBits))
			writes++
		}
		return 0
	})
	ctrl.vtbl[slotControllergetZoomFactor] = syscall.NewCallback(func(_, out uintptr) uintptr {
		*(*float64)(unsafe.Pointer(out)) = zoom
		return 0
	})
	ctrl.vtbl[slotControlleraddZoomFactorChanged] = syscall.NewCallback(func(_, h, out uintptr) uintptr {
		callback = h
		_ = slot(callback, 1) // keep the event handler until removal
		*(*int64)(unsafe.Pointer(out)) = token
		return 0
	})
	ctrl.vtbl[slotControllerremoveZoomFactorChanged] = syscall.NewCallback(func(_, got uintptr) uintptr {
		removed = got
		_ = slot(callback, 2)
		callback = 0
		return 0
	})
	var lock nativeZoomLock
	lock.attach(ctrl.address())
	t.Cleanup(func() { lock.detach(ctrl.address()) })
	if !lock.watching || zoom != desktopZoomFactor || writes != 1 || callback == 0 {
		t.Fatal("controller did not initialize at 100% and subscribe")
	}
	_ = slot(callback, 3, ctrl.address(), 0)
	if writes != 1 {
		t.Fatal("unnecessary write at the fixed zoom")
	}
	zoom = .8
	_ = slot(callback, 3, ctrl.address(), 0)
	if zoom != desktopZoomFactor || writes != 2 {
		t.Fatal("controller did not restore 100% after a change")
	}
	lock.detach(ctrl.address())
	if lock.watching || removed != token || callback != 0 {
		t.Fatal("event subscription leaked during detach")
	}
	runtime.KeepAlive(ctrl)
}

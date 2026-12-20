//go:build windows && amd64

package main

import (
	"io"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

const wmSetupFinished = 0x8003

func setupWindowProc(hwnd uintptr, msg uint32, w, l uintptr) uintptr {
	if result, handled := startupCanvasMessage(hwnd, msg, w); handled {
		return result
	}
	switch msg {
	case wmClose:
		return 0 // setup owns a temporary bootstrap; keep visibility until it stops.
	case wmSetupFinished:
		destroyWindow.Call(hwnd)
		return 0
	case wmDestroy:
		postQuit.Call(0)
		return 0
	}
	r, _, _ := defaultWindowProc.Call(hwnd, uintptr(msg), w, l)
	return r
}
func showSetupProgress(input io.Reader) func() {
	if _, ok := input.(*consentReader); !ok {
		return func() {}
	}
	done := make(chan struct{})
	hwndReady := make(chan uintptr, 1)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		defer close(done)
		h, _, _ := moduleHandle.Call(0)
		class := wide("BobbyScoutSetupProgressW1")
		cursor, _, _ := loadCursor.Call(0, 32512)
		wc := winClass{proc: windows.NewCallback(setupWindowProc), instance: h, cursor: cursor, brush: 6, name: uintptr(unsafe.Pointer(class))}
		wc.size = uint32(unsafe.Sizeof(wc))
		if n, _, _ := registerClass.Call(uintptr(unsafe.Pointer(&wc))); n == 0 {
			hwndReady <- 0
			return
		}
		w, _, _ := createWindow.Call(0, uintptr(unsafe.Pointer(class)), uintptr(unsafe.Pointer(wide(desktopProductName+" setup"))), 0x00c80000|wsClipChildren,
			cwDefault, cwDefault, 550, 150, 0, 0, h, 0)
		hwndReady <- w
		if w == 0 {
			return
		}
		createWindow.Call(0, uintptr(unsafe.Pointer(wide("STATIC"))), uintptr(unsafe.Pointer(wide("Setting up the "+desktopProductName+" local parser…\r\nThis window closes when setup finishes."))),
			wsChild|wsVisible, 24, 25, 495, 60, w, 0, h, 0)
		showWindow.Call(w, 1)
		updateWindow.Call(w)
		var m winMessage
		for {
			n, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
			if int32(n) <= 0 {
				break
			}
			translateMessage.Call(uintptr(unsafe.Pointer(&m)))
			dispatchMessage.Call(uintptr(unsafe.Pointer(&m)))
		}
	}()
	w := <-hwndReady
	return func() {
		if w != 0 {
			postMessage.Call(w, wmSetupFinished, 0, 0)
		}
		<-done
	}
}

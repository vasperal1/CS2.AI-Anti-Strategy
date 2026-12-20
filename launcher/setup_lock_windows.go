//go:build windows

package main

import (
	"errors"

	"golang.org/x/sys/windows"
)

// No sharing grants only one setup a handle on this path, including across
// Windows sessions using the same profile. The non-inherited handle closes
// when CS2.AI exits. The zero-byte guard file intentionally stays in cache;
// deleting it on close would race another launcher already opening the path.
func holdSetupLock(path string) (func(), error) {
	p, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(p, windows.GENERIC_READ|windows.GENERIC_WRITE,
		0, nil, windows.OPEN_ALWAYS, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if errors.Is(err, windows.ERROR_SHARING_VIOLATION) || errors.Is(err, windows.ERROR_LOCK_VIOLATION) {
		return nil, errSetupBusy
	}
	if err != nil {
		return nil, err
	}
	return func() { _ = windows.CloseHandle(h) }, nil
}

//go:build unix

package main

import (
	"errors"
	"os"

	"golang.org/x/sys/unix"
)

// This path only supports development checks; the actual preview uses Win32.
func holdSetupLock(path string) (func(), error) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	err = unix.Flock(int(f.Fd()), unix.LOCK_EX|unix.LOCK_NB)
	if err != nil {
		_ = f.Close()
		if errors.Is(err, unix.EWOULDBLOCK) || errors.Is(err, unix.EAGAIN) {
			return nil, errSetupBusy
		}
		return nil, err
	}
	return func() { _ = f.Close() }, nil
}

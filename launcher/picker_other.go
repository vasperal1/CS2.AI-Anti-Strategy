//go:build !windows

package main

import "errors"

func pickFolder() (string, bool, error) {
	return "", false, errors.New("native folder selection requires Windows")
}

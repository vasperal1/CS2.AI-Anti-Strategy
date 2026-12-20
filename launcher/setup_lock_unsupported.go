//go:build !windows && !unix

package main

import "errors"

func holdSetupLock(string) (func(), error) {
	return nil, errors.New("the first-run setup lock is not available on this platform")
}

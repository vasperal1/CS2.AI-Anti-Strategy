//go:build !windows

package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
)

type platformDesktop struct{}

func loadDesktop(string) (*platformDesktop, error) {
	return nil, errors.New(desktopProductName + " desktop requires Windows x64")
}
func (d *platformDesktop) close() {}
func (d *platformDesktop) open(string, <-chan struct{}, string) error {
	return errors.New("desktop is Windows-only")
}
func setupPrompt() io.Reader         { return os.Stdin }
func prepareHiddenProcess(*exec.Cmd) {}
func newProcessOwnership() (func(*os.Process) error, func(), error) {
	return func(*os.Process) error { return nil }, func() {}, nil
}
func reportStartupError(err error) { fmt.Fprintln(os.Stderr, desktopProductName+":", err) }

func prepareOwnedProcess(*exec.Cmd)      {}
func showSetupProgress(io.Reader) func() { return func() {} }

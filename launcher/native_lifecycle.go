package main

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"time"
)

// After readiness, the renderer owns the session. Closing it ends the
// backend; a backend exit signals a still-open renderer. The launcher always
// reaps its direct child. The Windows caller adds an exclusive per-session job.
func serveDesktopProcess(cmd *exec.Cmd, token string, startup time.Duration, probe func(string) bool,
	own func(*os.Process) error, open func(string, <-chan struct{}) error) error {
	pipe, err := cmd.StdoutPipe()
	if err != nil {
		return fmt.Errorf("could not read the local parser readiness: %w", err)
	}
	if err = cmd.Start(); err != nil {
		_ = pipe.Close()
		return fmt.Errorf("could not start the local parser: %w", err)
	}
	stop := func() { _ = cmd.Process.Kill(); _ = pipe.Close() }
	if err = own(cmd.Process); err != nil {
		stop()
		_ = cmd.Wait()
		return errors.New("could not isolate the local parser; it was stopped")
	}
	ready := make(chan string, 1)
	done := make(chan struct{})
	var exitErr error
	go func() {
		defer close(done)
		lines := bufio.NewScanner(pipe)
		lines.Buffer(make([]byte, 1024), 1024*1024)
		sent := false
		for lines.Scan() {
			if addr, ok := serverURL(lines.Text()); ok && !sent {
				ready <- addr
				sent = true
			}
		}
		if err := lines.Err(); err != nil {
			_ = cmd.Process.Kill()
		}
		exitErr = cmd.Wait()
	}()
	defer func() { stop(); <-done }()
	timer := time.NewTimer(startup)
	defer timer.Stop()
	var addr string
	select {
	case addr = <-ready:
	case <-done:
		if exitErr != nil {
			return fmt.Errorf("local parser exited before it was ready: %w", exitErr)
		}
		return errors.New("local parser closed before it was ready")
	case <-timer.C:
		return errors.New("local parser did not start in time; close CS2.AI and try again")
	}
	for retries := 0; retries < 15; retries++ {
		if probe(addr) {
			select {
			case <-done:
				return errors.New("local parser closed just after startup")
			default:
			}
			return open(browserSessionURL(addr, token), done)
		}
		select {
		case <-done:
			if exitErr != nil {
				return fmt.Errorf("local parser exited before it passed readiness: %w", exitErr)
			}
			return errors.New("local parser closed before passing readiness")
		case <-timer.C:
			return errors.New("local parser did not pass readiness in time")
		case <-time.After(100 * time.Millisecond):
		}
	}
	return errors.New("local parser did not pass its readiness check")
}

package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"testing"
	"time"
)

const helperMode = "BOBBY_STARTUP_HELPER_MODE"
const demoAddr = "http://127.0.0.1:32119/"
const demoToken = "fictional-startup-token"

func TestStartupHelperProcess(t *testing.T) {
	switch os.Getenv(helperMode) {
	case "clean":
		return
	case "nonzero":
		os.Exit(7)
	case "quiet":
		time.Sleep(10 * time.Second)
	case "closed-output":
		_ = os.Stdout.Close()
		time.Sleep(10 * time.Second)
	case "ready", "exit-after-ready":
		fmt.Println("Bobby Scout · " + demoAddr)
		if os.Getenv(helperMode) == "exit-after-ready" {
			time.Sleep(350 * time.Millisecond)
			os.Exit(7)
		}
		time.Sleep(10 * time.Second)
	}
}
func startupHelper(t *testing.T, mode string) *exec.Cmd {
	t.Helper()
	file, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	c := exec.Command(file, "-test.run=^TestStartupHelperProcess$")
	c.Env = append(os.Environ(), helperMode+"="+mode)
	return c
}
func noJob(*os.Process) error { return nil }

func TestReadinessFailureNeverOpensWindow(t *testing.T) {
	for _, mode := range []string{"clean", "nonzero", "quiet", "closed-output"} {
		t.Run(mode, func(t *testing.T) {
			c := startupHelper(t, mode)
			err := serveDesktopProcess(c, demoToken, 400*time.Millisecond, func(string) bool { t.Error("early readiness probe"); return true }, noJob,
				func(string, <-chan struct{}) error { t.Error("window opened with failed parser"); return nil })
			if err == nil || c.ProcessState == nil {
				t.Fatalf("expected actionable failure and child reap: %v", err)
			}
			if mode == "nonzero" {
				var e *exec.ExitError
				if !errors.As(err, &e) || e.ExitCode() != 7 {
					t.Fatal("lost child failure", err)
				}
			}
		})
	}
}

func TestWindowCloseStopsAndReapsParser(t *testing.T) {
	c := startupHelper(t, "ready")
	owned, probes, opened := false, 0, 0
	err := serveDesktopProcess(c, demoToken, time.Second,
		func(a string) bool { probes++; return owned && a == demoAddr },
		func(p *os.Process) error { owned = p.Pid > 0; return nil },
		func(a string, done <-chan struct{}) error {
			opened++
			if a != demoAddr+"#bobby_token="+demoToken {
				t.Error("wrong local desktop URI")
			}
			select {
			case <-done:
				t.Error("parser ended before the app closed")
			default:
			}
			return nil
		})
	if err != nil || c.ProcessState == nil || !owned || opened != 1 || probes != 1 {
		t.Fatalf("exit cleanup failed: %v", err)
	}
}
func TestNoDefaultBrowserFallbackWhenWindowFails(t *testing.T) {
	c := startupHelper(t, "ready")
	wanted := errors.New("WebView2 did not initialize")
	opened := 0
	err := serveDesktopProcess(c, demoToken, time.Second, func(string) bool { return true }, noJob,
		func(string, <-chan struct{}) error { opened++; return wanted })
	if !errors.Is(err, wanted) || opened != 1 || c.ProcessState == nil {
		t.Fatal("window failure did not propagate and stop child", err)
	}
}
func TestParserExitNotifiesOpenWindow(t *testing.T) {
	c := startupHelper(t, "exit-after-ready")
	wanted := errors.New("local parser stopped")
	err := serveDesktopProcess(c, demoToken, time.Second, func(string) bool { return true }, noJob, func(_ string, done <-chan struct{}) error {
		select {
		case <-done:
			return wanted
		case <-time.After(3 * time.Second):
			return errors.New("renderer was not notified")
		}
	})
	if !errors.Is(err, wanted) || c.ProcessState == nil {
		t.Fatal(err)
	}
}
func TestFailedOwnershipNeverPermitsReadiness(t *testing.T) {
	c := startupHelper(t, "ready")
	err := serveDesktopProcess(c, demoToken, time.Second, func(string) bool { t.Error("probe before owning parser"); return true },
		func(*os.Process) error { return errors.New("job denied") }, func(string, <-chan struct{}) error { t.Error("opened without isolated parser"); return nil })
	if err == nil || !strings.Contains(err.Error(), "isolate") || c.ProcessState == nil {
		t.Fatal("left unowned parser", err)
	}
}

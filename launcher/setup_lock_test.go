//go:build windows || unix

package main

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestSetupLockReleasesAfterForcedExit(t *testing.T) {
	mode := os.Getenv("BOBBY_TEST_HOLD_SETUP_LOCK")
	if mode != "" {
		release, err := holdSetupLock(mode)
		if err != nil {
			t.Fatal(err)
		}
		defer release()
		fmt.Println("held")
		_, _ = bufio.NewReader(os.Stdin).ReadString('\n')
		return
	}
	path := filepath.Join(t.TempDir(), "setup-v2.guard")
	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestSetupLockReleasesAfterForcedExit$")
	cmd.Env = append(os.Environ(), "BOBBY_TEST_HOLD_SETUP_LOCK="+path)
	cmd.Stderr = os.Stderr
	input, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	defer input.Close()
	output, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Start(); err != nil {
		t.Fatal(err)
	}
	reaped := false
	defer func() {
		_ = cmd.Process.Kill()
		if !reaped {
			_ = cmd.Wait()
		}
	}()
	if line, err := bufio.NewReader(output).ReadString('\n'); err != nil || strings.TrimSpace(line) != "held" {
		t.Fatalf("child did not obtain the lock: %q %v", line, err)
	}
	if release, err := holdSetupLock(path); !errors.Is(err, errSetupBusy) {
		if release != nil {
			release()
		}
		t.Fatalf("second process did not receive busy: %v", err)
	}
	_ = cmd.Process.Kill()
	_ = cmd.Wait()
	reaped = true
	release, err := holdSetupLock(path)
	if err != nil {
		t.Fatalf("first-run setup could not resume after forced exit: %v", err)
	}
	release()
}

func TestSetupRecoversWithLegacyGuardAndReusesCompletedInstall(t *testing.T) {
	cache := t.TempDir()
	if err := os.Mkdir(filepath.Join(cache, "setup.lock"), 0700); err != nil {
		t.Fatal(err)
	}
	pins := []byte("pinned fixture")
	probe := errors.New("download would start")
	_, err := setupWithDownload(".", cache, pins, nil, strings.NewReader("Y\n"), func(string) error { return probe })
	if !errors.Is(err, probe) {
		t.Fatalf("legacy abandoned guard stopped retry: %v", err)
	}
	old := digest([]byte("bobby-bootstrap-v1\n" + uvVersion + "\n" + pyVersion + "\n" + digest(pins)))
	base := filepath.Join(cache, old[:24])
	python := filepath.Join(base, "venv", "Scripts", "python.exe")
	if err := os.MkdirAll(filepath.Dir(python), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(python, []byte("synthetic executable marker"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(base, "installed.sha256"), []byte(old+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	got, err := setupWithDownload(".", cache, pins, nil, strings.NewReader("N\n"), func(string) error { return probe })
	if err != nil || got != python {
		t.Fatalf("completed runtime did not reopen without another setup: %q %v", got, err)
	}
}

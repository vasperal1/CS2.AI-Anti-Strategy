package main

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"testing"
)

func TestFolderPickerJSON(t *testing.T) {
	for _, tc := range []struct {
		path     string
		selected bool
		want     pickerReply
	}{
		{`C:\Users\Scout\Déc 2\demos`, true, pickerReply{Status: "selected", Path: `C:\Users\Scout\Déc 2\demos`}},
		{`untrusted value is ignored on cancel`, false, pickerReply{Status: "cancelled"}},
	} {
		var output bytes.Buffer
		if err := writePickerReply(&output, tc.path, tc.selected); err != nil {
			t.Fatal(err)
		}
		var got pickerReply
		if err := json.Unmarshal(output.Bytes(), &got); err != nil || got != tc.want || strings.Count(output.String(), "\n") != 1 {
			t.Fatalf("unexpected helper result: %q (%v)", output.String(), err)
		}
	}
	var out bytes.Buffer
	if err := writePickerReply(&out, "", true); err == nil || out.Len() != 0 {
		t.Fatal("invalid selection did not fail cleanly")
	}
}

func TestFreshFolderSessionNoInheritedSecrets(t *testing.T) {
	t.Setenv("BOBBY_LIBRARY_TOKEN", "inherited-secret")
	t.Setenv("BOBBY_LIBRARY_CONFIG", "inherited-path")
	t.Setenv("BOBBY_LIBRARY_DB", "inherited-database")
	t.Setenv("BOBBY_LIBRARY_OWNER_PID", "inherited-owner")
	t.Setenv("BOBBY_PICKER_EXE", "inherited-exe")
	cache := t.TempDir()
	exe := filepath.Join(cache, desktopLaunchFile)
	env := cleanEnv(cache, cache)
	if strings.Contains(strings.Join(env, "\n"), "inherited-") {
		t.Fatal("launcher forwarded inherited folder capabilities")
	}
	first, env, err := newFolderSession(exe, cache)
	if err != nil {
		t.Fatal(err)
	}
	second, _, err := newFolderSession(exe, cache)
	token, decodeErr := hex.DecodeString(first)
	if err != nil || decodeErr != nil || len(token) != 32 || first == second {
		t.Fatal("folder session tokens must be independent random 256-bit values")
	}
	if got := strings.Join(env, "\n"); got !=
		"BOBBY_PICKER_EXE="+exe+"\nBOBBY_LIBRARY_CONFIG="+filepath.Join(cache, "BobbyScout", "demo-library.json")+"\nBOBBY_LIBRARY_DB="+filepath.Join(cache, "BobbyScout", "library.sqlite3")+"\nBOBBY_LIBRARY_OWNER_PID="+strconv.Itoa(os.Getpid())+"\nBOBBY_LIBRARY_TOKEN="+first {
		t.Fatal("launcher folder environment did not match the contract")
	}
	if _, _, err := newFolderSession("relative.exe", cache); err == nil {
		t.Fatal("relative picker executable was accepted")
	}
}

func TestOpenURLCarriesTokenOnlyInFragment(t *testing.T) {
	addr, good := serverURL("Bobby Scout · http://127.0.0.1:27511/")
	if !good {
		t.Fatal("expected bootstrap URL")
	}
	u, err := url.Parse(browserSessionURL(addr, "abcd"))
	if err != nil || u.Host != "127.0.0.1:27511" || u.Path != "/" ||
		u.RawQuery != "" || u.Fragment != "bobby_token=abcd" || u.RequestURI() != "/" {
		t.Fatalf("unexpected bootstrap URL: %s (%v)", u, err)
	}
}

func TestNonWindowsPickerDoesNotFallbackToAPath(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Windows picker needs manual interaction")
	}
	if path, selected, err := pickFolder(); err == nil || selected || path != "" {
		t.Fatal("non-Windows helper did not fail closed")
	}
}

func TestPickerTargetsOnlyThisLaunchersDesktopWindow(t *testing.T) {
	windows := map[uintptr]uintptr{0: 11, 11: 12}
	pids := map[uintptr]uint32{11: 203, 12: 204}
	next := func(after uintptr) uintptr { return windows[after] }
	pid := func(w uintptr) uint32 { return pids[w] }
	for _, tc := range []struct {
		text string
		want uintptr
	}{
		{"204", 12}, {"203", 11}, {"1", 0}, {"", 0}, {"0", 0}, {"-1", 0}, {"4294967296", 0},
	} {
		if got := pickOwner(tc.text, next, pid); got != tc.want {
			t.Errorf("owner(%q) = %v; want %v", tc.text, got, tc.want)
		}
	}
}
func TestExtractionLocationNeverChangesLibraryPath(t *testing.T) {
	local := t.TempDir()
	var prev string
	for _, copy := range []string{"original preview", "fresh preview"} {
		exe := filepath.Join(t.TempDir(), copy, desktopLaunchFile)
		_, env, err := newFolderSession(exe, local)
		if err != nil {
			t.Fatal(err)
		}
		var db string
		for _, s := range env {
			if strings.HasPrefix(s, "BOBBY_LIBRARY_DB=") {
				db = strings.TrimPrefix(s, "BOBBY_LIBRARY_DB=")
			}
		}
		if db != filepath.Join(local, "BobbyScout", "library.sqlite3") || (prev != "" && prev != db) {
			t.Fatal("unstable database location")
		}
		prev = db
	}
}

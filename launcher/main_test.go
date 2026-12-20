package main

import (
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestURLFromChild(t *testing.T) {
	ok := "Bobby Scout · http://127.0.0.1:12345/"
	if got, yes := serverURL(ok); !yes || got != "http://127.0.0.1:12345/" {
		t.Fatal(got, yes)
	}
	for _, bad := range []string{
		"http://127.0.0.1:1/", ok + "tail", "Bobby Scout · http://localhost:80/",
		"Bobby Scout · http://127.0.0.1:65536/", "Bobby Scout · http://127.0.0.1:0/",
		"Bobby Scout · http://127.0.0.1:90/ & powershell",
		"Bobby Scout · http://127.0.0.1:90@evil.example/",
	} {
		if _, yes := serverURL(bad); yes {
			t.Fatal("accepted:", bad)
		}
	}
}

func TestReadiness(t *testing.T) {
	redirectCalled := false
	for _, tc := range []struct {
		body string
		ok   bool
	}{
		{`{"ok":true,"api":"bobby-scout"}`, true},
		{`{"ok":true,"api":"other"}`, false},
		{"redirect", false},
	} {
		s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path != "/api/health" {
				redirectCalled = true
				http.Error(w, "unexpected path", 400)
				return
			}
			if tc.body == "redirect" {
				http.Redirect(w, r, "/bad", http.StatusTemporaryRedirect)
			} else {
				fmt.Fprint(w, tc.body)
			}
		}))
		if got := healthy(s.URL + "/"); got != tc.ok {
			t.Errorf("expected %v for %s, got %v", tc.ok, tc.body, got)
		}
		s.Close()
	}
	if redirectCalled {
		t.Fatal("readiness redirect was followed")
	}
}

func TestRequirements(t *testing.T) {
	prevSHA := requirementsSHA
	defer func() { requirementsSHA = prevSHA }()
	path := filepath.Join(t.TempDir(), "requirements-beta.txt")
	write := func(data string) {
		t.Helper()
		if err := os.WriteFile(path, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	pins := "# test\ndemoparser2==0.42.2\ncolorama==0.4.6; platform_system == \"Windows\"\n"
	requirementsSHA = digest([]byte(pins))
	write(pins)
	if _, err := readPins(path); err != nil {
		t.Fatal(err)
	}
	write(pins + "\n")
	if _, err := readPins(path); err == nil {
		t.Fatal("accepted changed pins")
	}
	directives := "--extra-index-url https://bad.invalid\n"
	write(directives)
	requirementsSHA = digest([]byte(directives))
	if _, err := readPins(path); err == nil {
		t.Fatal("accepted directives")
	}
}

func TestArchive(t *testing.T) {
	if _, err := uvMember([]byte("modified archive")); err == nil {
		t.Fatal("skipped checksum validation")
	}
	if fixture := os.Getenv("BOBBY_TEST_UV_ZIP"); fixture != "" {
		raw, err := os.ReadFile(fixture)
		if err != nil {
			t.Fatal(err)
		}
		b, err := uvMember(raw)
		if err != nil || !strings.HasPrefix(string(b[:2]), "MZ") {
			t.Fatal("official archive did not validate", err)
		}
	}
}

func TestNetworkRequiresConsent(t *testing.T) {
	cache := filepath.Join(t.TempDir(), "not-created")
	_, err := setup(".", cache, []byte("fixture"), nil, strings.NewReader("no\n"))
	if err == nil || !strings.Contains(err.Error(), "cancelled") {
		t.Fatal("did not cancel")
	}
	if _, err := os.Stat(cache); !os.IsNotExist(err) {
		t.Fatal("created state before consent")
	}
}

func TestManagedPythonArgumentsAndInheritedEnvironment(t *testing.T) {
	t.Setenv("UV_PYTHON_PREFERENCE", "system")
	t.Setenv("UV_MANAGED_PYTHON", "0")
	t.Setenv("UV_PYTHON_INSTALL_REGISTRY", "1")
	env := strings.Join(cleanEnv(".", "cache"), "\n") + "\n"
	for _, banned := range []string{"UV_PYTHON_PREFERENCE=", "UV_MANAGED_PYTHON=", "UV_PYTHON_INSTALL_REGISTRY=1"} {
		if strings.Contains(env, banned) {
			t.Fatalf("conflicting or unsafe setting retained: %s", banned)
		}
	}
	for _, wanted := range []string{"UV_NO_CONFIG=1\n", "UV_PYTHON_INSTALL_REGISTRY=0\n", "UV_PYTHON_INSTALL_BIN=0\n"} {
		if !strings.Contains(env, wanted) {
			t.Fatalf("missing bootstrap setting: %s", wanted)
		}
	}
	steps := uvCommands("python", "venv", "pins")
	if len(steps) != 4 ||
		strings.Join(steps[1], " ") != "venv --python 3.12 --managed-python --no-python-downloads --clear venv" {
		t.Fatalf("unexpected uv venv invocation: %v", steps)
	}
	for _, step := range steps {
		for _, arg := range step {
			if arg == "--python-preference" {
				t.Fatalf("conflicting flag retained: %v", step)
			}
		}
	}
}

func TestOrdinarySetupFailureLeavesPartialPythonAndReleasesLock(t *testing.T) {
	cache := t.TempDir()
	managed := filepath.Join(cache, "python")
	if err := os.Mkdir(managed, 0700); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(managed, "previous-runtime")
	if err := os.WriteFile(marker, []byte("preserve"), 0600); err != nil {
		t.Fatal(err)
	}
	want := errors.New("simulated setup failure")
	for i := 0; i < 2; i++ {
		_, err := setupWithDownload(".", cache, []byte("fixture"), nil, strings.NewReader("Y\n"),
			func(string) error { return want })
		if !errors.Is(err, want) {
			t.Fatalf("attempt %d did not reach bootstrap: %v", i, err)
		}
		unlock, err := holdSetupLock(filepath.Join(cache, "setup-v2.guard"))
		if err != nil {
			t.Fatalf("ordinary failure left the launcher locked: %v", err)
		}
		unlock()
		if data, err := os.ReadFile(marker); err != nil || string(data) != "preserve" {
			t.Fatal("ordinary failure did not preserve managed Python files")
		}
	}
}

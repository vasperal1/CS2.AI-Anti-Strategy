// CS2.AI's private local desktop preview bootstrap. The Windows x64 build uses
// the pinned WebView2 loader. No bundled Python, wheels or installer shell.
package main

import (
	"archive/zip"
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"time"
)

const (
	desktopProductName = "CS2.AI"
	desktopLaunchFile  = "Start CS2.AI.exe"
	uvVersion          = "0.13.17"
	uvURL              = "https://github.com/astral-sh/uv/releases/download/" + uvVersion + "/uv-x86_64-pc-windows-msvc.zip"
	uvSHA              = "36f0b1614657755db8782842a627bc56f293a6275cfc5d14fa2d62b215646a55"
	pyVersion          = "3.12"
	maxZipBytes        = 24 << 20
	maxExeBytes        = 64 << 20
)

var (
	// Filled from the release's exact project file using -ldflags.
	requirementsSHA string
	// Preserve the internal Python-to-launcher readiness protocol across rebrands.
	serverLine = regexp.MustCompile(`^Bobby Scout · http://127\.0\.0\.1:([0-9]{1,5})/$`)
	pinLine    = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]*==[0-9][A-Za-z0-9.+!-]*(; platform_system == "Windows")?$`)
)

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func serverURL(line string) (string, bool) {
	m := serverLine.FindStringSubmatch(line)
	if m == nil {
		return "", false
	}
	port, err := strconv.ParseUint(m[1], 10, 16)
	if err != nil || port == 0 {
		return "", false
	}
	return fmt.Sprintf("http://127.0.0.1:%d/", port), true
}

func readPins(path string) ([]byte, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if len(b) > 16_384 || requirementsSHA == "" || digest(b) != requirementsSHA {
		return nil, errors.New("requirements-beta.txt does not match this launcher; re-extract the complete release ZIP")
	}
	n := 0
	for _, line := range strings.Split(string(b), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if !pinLine.MatchString(line) {
			return nil, errors.New("unexpected requirements format")
		}
		n++
	}
	if n == 0 {
		return nil, errors.New("empty requirements file")
	}
	return b, nil
}

func cleanEnv(root, cache string) []string {
	env := make([]string, 0, len(os.Environ())+12)
	for _, entry := range os.Environ() {
		key, _, _ := strings.Cut(entry, "=")
		up := strings.ToUpper(key)
		if strings.HasPrefix(up, "UV_") || strings.HasPrefix(up, "PYTHON") ||
			strings.HasPrefix(up, "PIP_") || up == "VIRTUAL_ENV" ||
			strings.HasPrefix(up, "BOBBY_LIBRARY_") || up == "BOBBY_PICKER_EXE" {
			continue
		}
		env = append(env, entry)
	}
	return append(env,
		"UV_NO_MODIFY_PATH=1", "UV_NO_CONFIG=1", "UV_PYTHON_INSTALL_REGISTRY=0",
		"UV_PYTHON_INSTALL_BIN=0",
		"UV_PYTHON_INSTALL_DIR="+filepath.Join(cache, "python"),
		"UV_CACHE_DIR="+filepath.Join(cache, "downloads"),
		"UV_NO_PROGRESS=1", "UV_LINK_MODE=copy", "PYTHONPATH="+filepath.Join(root, "src"),
		"PYTHONNOUSERSITE=1", "PYTHONDONTWRITEBYTECODE=1", "PYTHONUTF8=1")
}

func runProcess(program, root string, env []string, argv ...string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, program, argv...)
	cmd.Env, cmd.Dir = env, root
	// Own setup subprocesses too. Otherwise a force-closed launcher
	// could release the setup lock while uv/Python still edits its venv.
	prepareOwnedProcess(cmd)
	cmd.Stdout, cmd.Stderr = io.Discard, io.Discard
	own, closeJob, err := newProcessOwnership()
	if err != nil {
		return err
	}
	defer closeJob()
	if err := cmd.Start(); err != nil {
		return err
	}
	if err := own(cmd.Process); err != nil {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		return errors.New("could not isolate the setup process; it was stopped")
	}
	err = cmd.Wait()
	if ctx.Err() != nil {
		return errors.New("that setup step timed out; check the network and reopen CS2.AI to retry")
	}
	return err
}

func fileOK(path string) bool {
	fi, err := os.Stat(path)
	return err == nil && fi.Mode().IsRegular()
}

func httpsURL(req *http.Request) bool {
	host := req.URL.Hostname()
	return req.URL.Scheme == "https" && req.URL.User == nil &&
		(host == "github.com" || host == "release-assets.githubusercontent.com" || host == "objects.githubusercontent.com")
}

func uvMember(raw []byte) ([]byte, error) {
	if digest(raw) != uvSHA {
		return nil, errors.New("uv archive failed its published SHA-256 check")
	}
	z, err := zip.NewReader(bytes.NewReader(raw), int64(len(raw)))
	if err != nil {
		return nil, err
	}
	var target *zip.File
	for _, f := range z.File {
		// Read only this member. No archive-supplied path is used for writes.
		if f.Name != "uv.exe" && f.Name != "uv-x86_64-pc-windows-msvc/uv.exe" {
			continue
		}
		if target != nil || f.Mode().Type() != 0 || f.UncompressedSize64 > maxExeBytes {
			return nil, errors.New("uv archive has an unexpected executable")
		}
		target = f
	}
	if target == nil {
		return nil, errors.New("uv archive did not contain the expected executable")
	}
	r, err := target.Open()
	if err != nil {
		return nil, err
	}
	defer r.Close()
	b, err := io.ReadAll(io.LimitReader(r, maxExeBytes+1))
	if err != nil || len(b) > maxExeBytes || len(b) < 2 || string(b[:2]) != "MZ" {
		return nil, errors.New("uv archive executable failed validation")
	}
	return b, nil
}

func getUV(path string) error {
	client := &http.Client{
		Timeout: 120 * time.Second,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			if len(via) > 4 || !httpsURL(req) {
				return errors.New("unexpected download redirect")
			}
			return nil
		},
	}
	resp, err := client.Get(uvURL)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 || resp.ContentLength > maxZipBytes {
		return fmt.Errorf("uv download: unexpected response (%s)", resp.Status)
	}
	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxZipBytes+1))
	if err != nil {
		return err
	}
	if len(raw) > maxZipBytes {
		return errors.New("uv download was too large")
	}
	bin, err := uvMember(raw)
	if err != nil {
		return err
	}
	return os.WriteFile(path, bin, 0600)
}

func uvCommands(python, venv, pinsPath string) [][]string {
	// --managed-python and UV_PYTHON_PREFERENCE are mutually exclusive even
	// when both select managed Python. cleanEnv drops every inherited UV_*.
	return [][]string{
		{"python", "install", pyVersion, "--no-bin"},
		{"venv", "--python", pyVersion, "--managed-python", "--no-python-downloads", "--clear", venv},
		{"pip", "install", "--python", python, "--no-deps", "--only-binary", ":all:", "--default-index", "https://pypi.org/simple", "-r", pinsPath},
		{"pip", "check", "--python", python},
	}
}

func setup(root, cache string, pins []byte, env []string, input io.Reader) (string, error) {
	return setupWithDownload(root, cache, pins, env, input, getUV)
}

func setupWithDownload(root, cache string, pins []byte, env []string, input io.Reader, download func(string) error) (string, error) {
	// Keep reusing a completed v1 setup. A new setup gets its own venv if
	// an older launcher was interrupted, so it never clears the old venv.
	setupKey := func(version string) string {
		return digest([]byte(version + "\n" + uvVersion + "\n" + pyVersion + "\n" + digest(pins)))
	}
	key := setupKey("bobby-bootstrap-v2")
	legacy := setupKey("bobby-bootstrap-v1")
	base := filepath.Join(cache, key[:24])
	marker := filepath.Join(base, "installed.sha256")
	python := filepath.Join(base, "venv", "Scripts", "python.exe")
	readyPython := func() string {
		for _, candidate := range []string{key, legacy} {
			dir := filepath.Join(cache, candidate[:24])
			program := filepath.Join(dir, "venv", "Scripts", "python.exe")
			b, err := os.ReadFile(filepath.Join(dir, "installed.sha256"))
			if err == nil && string(b) == candidate+"\n" && fileOK(program) {
				return program
			}
		}
		return ""
	}
	if ready := readyPython(); ready != "" {
		return ready, nil
	}

	response, err := bufio.NewReader(input).ReadString('\n')
	if err != nil || strings.ToUpper(strings.TrimSpace(response)) != "Y" {
		return "", errors.New("setup cancelled; no downloads started")
	}
	if err := os.MkdirAll(cache, 0700); err != nil {
		return "", err
	}
	// The kernel, not a persistent directory, owns this lock. A crash or
	// forced exit releases it automatically; never delete cache contents.
	release, err := holdSetupLock(filepath.Join(cache, "setup-v2.guard"))
	if errors.Is(err, errSetupBusy) {
		return "", errors.New("another CS2.AI setup is in progress; wait for it to finish or close the other CS2.AI window and try again")
	}
	if err != nil {
		return "", errors.New("could not open CS2.AI's first-run setup state; check access to Local AppData and reopen CS2.AI")
	}
	defer release()
	if ready := readyPython(); ready != "" {
		return ready, nil
	}
	if err := os.MkdirAll(base, 0700); err != nil {
		return "", err
	}
	stopProgress := showSetupProgress(input)
	defer stopProgress()

	tmp, err := os.MkdirTemp(base, "bootstrap-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(tmp) // Newly created scratch directory, never the library.
	uv := filepath.Join(tmp, "uv.exe")
	if err := download(uv); err != nil {
		return "", err
	}
	pinsPath := filepath.Join(tmp, "requirements-beta.txt")
	if err := os.WriteFile(pinsPath, pins, 0600); err != nil {
		return "", err
	}
	venv := filepath.Join(base, "venv")
	for _, argv := range uvCommands(python, venv, pinsPath) {
		if err := runProcess(uv, root, env, argv...); err != nil {
			return "", fmt.Errorf("setup failed at uv %s: %w", strings.Join(argv[:2], " "), err)
		}
	}
	if err := runProcess(python, root, env, "-P", "-c", "import struct, sys; assert sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8; import demoparser2, zstandard; import bobby.scout_server"); err != nil {
		return "", fmt.Errorf("Python environment verification failed: %w", err)
	}
	if err := os.WriteFile(marker+".tmp", []byte(key+"\n"), 0600); err != nil {
		return "", err
	}
	if err := os.Rename(marker+".tmp", marker); err != nil {
		return "", err
	}
	return python, nil
}

func healthy(addr string) bool { return healthyForEdition(addr, "") }

func healthyForEdition(addr, edition string) bool {
	// A loopback-only URL was validated above; never forward it to a proxy,
	// and never follow redirects supplied by a local service.
	t := &http.Transport{DialContext: (&net.Dialer{Timeout: 500 * time.Millisecond}).DialContext}
	defer t.CloseIdleConnections()
	c := &http.Client{
		Transport: t, Timeout: 900 * time.Millisecond,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	r, err := c.Get(addr + "api/health")
	if err != nil {
		return false
	}
	defer r.Body.Close()
	if r.StatusCode != http.StatusOK {
		return false
	}
	var payload struct {
		OK             bool
		API            string
		DesktopPackage struct{ Edition string }
	}
	return json.NewDecoder(io.LimitReader(r.Body, 16384)).Decode(&payload) == nil && payload.OK && payload.API == "bobby-scout" &&
		(edition == "" || payload.DesktopPackage.Edition == edition)
}

func serve(root, python, token, local string, env []string, desktop *platformDesktop) error {
	args := []string{"-P", "-m", "bobby.scout_server", "--port", "0", "--web-dir", filepath.Join(root, "web")}
	overlay := filepath.Join(root, "de_dust2.callouts.json")
	if fileOK(overlay) {
		args = append(args, "--callouts", overlay)
	}
	cmd := exec.Command(python, args...)
	cmd.Dir, cmd.Env = root, env
	prepareOwnedProcess(cmd)
	ownership, closeJob, err := newProcessOwnership()
	if err != nil {
		return err
	}
	defer closeJob()
	return serveDesktopProcess(cmd, token, 30*time.Second,
		func(addr string) bool { return healthyForEdition(addr, nativeEdition) }, ownership,
		func(addr string, done <-chan struct{}) error {
			return desktop.open(addr, done, filepath.Join(local, "BobbyScout", "desktop-webview"))
		})
}

func start() error {
	if runtime.GOOS != "windows" || runtime.GOARCH != "amd64" {
		return errors.New("this launcher is intended for Windows x64")
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	root := filepath.Dir(exe)
	if !fileOK(filepath.Join(root, "src", "bobby", "scout_server.py")) || !fileOK(filepath.Join(root, "web", "index.html")) {
		return errors.New("extract the entire ZIP first, then open " + desktopLaunchFile + " next to src/ and web/")
	}
	pins, err := readPins(filepath.Join(root, "requirements-beta.txt"))
	if err != nil {
		return err
	}
	local, err := os.UserCacheDir()
	if err != nil {
		return errors.New("Windows Local AppData folder not available")
	}
	desktop, err := loadDesktop(root)
	if err != nil {
		return err
	}
	defer desktop.close()
	cache := filepath.Join(local, "BobbyScout", "runtime")
	env := cleanEnv(root, cache)
	python, err := setup(root, cache, pins, env, setupPrompt())
	if err != nil {
		return err
	}
	token, folderEnv, err := newFolderSession(exe, local)
	if err != nil {
		return err
	}
	return serve(root, python, token, local, append(env, folderEnv...), desktop)
}

func main() {
	if len(os.Args) > 1 {
		if len(os.Args) != 2 || (os.Args[1] != pickerCommand && os.Args[1] != "--pick-folder") {
			fmt.Fprintln(os.Stderr, desktopProductName+": unknown launcher arguments")
			os.Exit(2)
		}
		path, selected, err := pickFolder()
		if err == nil {
			err = writePickerReply(os.Stdout, path, selected)
		}
		if err != nil {
			fmt.Fprintln(os.Stderr, desktopProductName+":", err)
			os.Exit(1)
		}
		return
	}
	if err := start(); err != nil {
		reportStartupError(err)
		os.Exit(1)
	}
}

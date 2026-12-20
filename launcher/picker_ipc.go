package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

const pickerCommand = "--bobby-choose-folder"
const desktopWindowClass = "BobbyScoutDesktopW1"

type pickerReply struct {
	Status string `json:"status"`
	Path   string `json:"path,omitempty"`
}

// The helper writes only a single JSON object to stdout for its parent.
// Cancellation is a successful command outcome with no filesystem path.
func writePickerReply(out io.Writer, path string, selected bool) error {
	if !selected {
		return json.NewEncoder(out).Encode(pickerReply{Status: "cancelled"})
	}
	if path == "" || strings.ContainsRune(path, 0) {
		return errors.New("invalid native folder selection")
	}
	return json.NewEncoder(out).Encode(pickerReply{Status: "selected", Path: path})
}

func newFolderSession(exe, cacheBase string) (string, []string, error) {
	if !filepath.IsAbs(exe) || !filepath.IsAbs(cacheBase) {
		return "", nil, errors.New("native folder session requires absolute application paths")
	}
	var secret [32]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return "", nil, fmt.Errorf("could not initialize the native folder session: %w", err)
	}
	token := hex.EncodeToString(secret[:])
	return token, []string{
		"BOBBY_PICKER_EXE=" + exe,
		"BOBBY_LIBRARY_CONFIG=" + filepath.Join(cacheBase, "BobbyScout", "demo-library.json"),
		"BOBBY_LIBRARY_DB=" + filepath.Join(cacheBase, "BobbyScout", "library.sqlite3"),
		"BOBBY_LIBRARY_OWNER_PID=" + strconv.Itoa(os.Getpid()),
		"BOBBY_LIBRARY_TOKEN=" + token,
	}, nil
}

func browserSessionURL(addr, token string) string {
	// addr has already passed serverURL. token is from crypto/rand and only
	// delivered in the URL fragment (never transmitted in the HTTP request).
	return addr + "#bobby_token=" + token
}

// pickOwner considers only the launcher's own desktop-class windows. The program
// may have several side-by-side instances with identical window captions.
func pickOwner(parentPID string, next func(uintptr) uintptr, pidOf func(uintptr) uint32) uintptr {
	pid, err := strconv.ParseUint(parentPID, 10, 32)
	if err != nil || pid == 0 {
		return 0
	}
	var after uintptr
	for i := 0; i < 1024; i++ {
		w := next(after)
		if w == 0 || w == after {
			return 0
		}
		if pidOf(w) == uint32(pid) {
			return w
		}
		after = w
	}
	return 0
}

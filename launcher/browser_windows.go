//go:build windows && amd64

package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"syscall"
	"unsafe"

	"github.com/wailsapp/go-webview2/pkg/combridge"
	"golang.org/x/sys/windows"
)

const loaderSHA = "3426dcc55fdfb8b5e7ac623cf33b4ccf283fbf68a0c5a65bddfdb4d749a8abee"
const runtimeInfo = "Microsoft Edge WebView2 Runtime is required for this preview. Install the official Evergreen x64 WebView2 Runtime if your device allows it, then reopen CS2.AI. CS2.AI does not open a browser as a fallback."
const (
	wmDestroy          = 0x0002
	wmSize             = 0x0005
	wmSysColorChange   = 0x0015
	wmSettingChange    = 0x001a
	wmThemeChanged     = 0x031a
	wmClose            = 0x0010
	wmTimer            = 0x0113
	wmParserEnded      = 0x8001
	wmWindowError      = 0x8002
	cwDefault          = 0x80000000
	wsOverlappedWindow = 0x00cf0000
	wsClipChildren     = 0x02000000
	wsChild            = 0x40000000
	wsVisible          = 0x10000000
)

var (
	user32            = windows.NewLazySystemDLL("user32.dll")
	kernel32          = windows.NewLazySystemDLL("kernel32.dll")
	ole32             = windows.NewLazySystemDLL("ole32.dll")
	createWindow      = user32.NewProc("CreateWindowExW")
	registerClass     = user32.NewProc("RegisterClassExW")
	defaultWindowProc = user32.NewProc("DefWindowProcW")
	destroyWindow     = user32.NewProc("DestroyWindow")
	showWindow        = user32.NewProc("ShowWindow")
	updateWindow      = user32.NewProc("UpdateWindow")
	postMessage       = user32.NewProc("PostMessageW")
	postQuit          = user32.NewProc("PostQuitMessage")
	getMessage        = user32.NewProc("GetMessageW")
	translateMessage  = user32.NewProc("TranslateMessage")
	dispatchMessage   = user32.NewProc("DispatchMessageW")
	getClientRect     = user32.NewProc("GetClientRect")
	moveWindow        = user32.NewProc("MoveWindow")
	loadCursor        = user32.NewProc("LoadCursorW")
	messageBox        = user32.NewProc("MessageBoxW")
	setTimer          = user32.NewProc("SetTimer")
	killTimer         = user32.NewProc("KillTimer")
	moduleHandle      = kernel32.NewProc("GetModuleHandleW")
	coInit            = ole32.NewProc("CoInitializeEx")
	coUninit          = ole32.NewProc("CoUninitialize")
	coTaskFree        = ole32.NewProc("CoTaskMemFree")
	evergreenVersion  = regexp.MustCompile("^[0-9]{1,4}(\\.[0-9]{1,6}){3}$")
)

type platformDesktop struct {
	dll    windows.Handle
	create uintptr
}
type winRect struct{ left, top, right, bottom int32 }
type winPoint struct{ x, y int32 }
type winMessage struct {
	window   uintptr
	id       uint32
	w, l     uintptr
	at       uint32
	point    winPoint
	reserved uint32
}
type winClass struct {
	size, style                                          uint32
	proc                                                 uintptr
	classExtra, windowExtra                              int32
	instance, icon, cursor, brush, menu, name, smallIcon uintptr
}

func wide(text string) *uint16 { return windows.StringToUTF16Ptr(text) }
func failed(hr uintptr) bool   { return int32(uint32(hr)) < 0 }
func shortError(stage string, hr uintptr) error {
	return fmt.Errorf("%s failed (0x%08x)", stage, uint32(hr))
}

// Decode only values written by the selected, SDK-pinned COM interfaces.
//
//go:uintptrescapes
func slot(obj uintptr, index int, args ...uintptr) uintptr {
	if obj == 0 {
		return uintptr(windows.E_POINTER)
	}
	table := *(*uintptr)(unsafe.Pointer(obj))
	entry := *(*uintptr)(unsafe.Pointer(table + uintptr(index)*unsafe.Sizeof(obj)))
	all := make([]uintptr, 1, len(args)+1)
	all[0] = obj
	all = append(all, args...)
	hr, _, _ := syscall.SyscallN(entry, all...)
	return hr
}

func loadDesktop(root string) (*platformDesktop, error) {
	path := filepath.Join(root, "launcher", "WebView2Loader.dll")
	f, err := os.Open(path)
	if err != nil {
		return nil, errors.New("the WebView2 loader is missing; extract the entire CS2.AI ZIP into a fresh folder")
	}
	b, err := io.ReadAll(io.LimitReader(f, 1<<20))
	_ = f.Close()
	if err != nil || digest(b) != loaderSHA {
		return nil, errors.New("the WebView2 loader did not match this package; extract the entire ZIP again")
	}
	lib, err := windows.LoadLibraryEx(path, 0, windows.LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|windows.LOAD_LIBRARY_SEARCH_SYSTEM32)
	if err != nil {
		return nil, errors.New("Windows could not load the bundled WebView2 loader; extract the entire ZIP again without changing device protections")
	}
	ok := false
	defer func() {
		if !ok {
			_ = windows.FreeLibrary(lib)
		}
	}()
	version, err := windows.GetProcAddress(lib, "GetAvailableCoreWebView2BrowserVersionString")
	if err != nil {
		return nil, errors.New("the bundled loader is incomplete; extract the entire ZIP again")
	}
	create, err := windows.GetProcAddress(lib, "CreateCoreWebView2EnvironmentWithOptions")
	if err != nil {
		return nil, errors.New("the bundled loader is incomplete; extract the entire ZIP again")
	}
	var versionPtr *uint16
	hr, _, _ := syscall.SyscallN(version, 0, uintptr(unsafe.Pointer(&versionPtr)))
	if versionPtr != nil {
		defer coTaskFree.Call(uintptr(unsafe.Pointer(versionPtr)))
	}
	if failed(hr) || versionPtr == nil || !evergreenVersion.MatchString(windows.UTF16PtrToString(versionPtr)) {
		return nil, errors.New(runtimeInfo)
	}
	ok = true
	return &platformDesktop{dll: lib, create: create}, nil
}
func (d *platformDesktop) close() {
	if d.dll != 0 {
		_ = windows.FreeLibrary(d.dll)
		d.dll = 0
	}
}
func prepareHiddenProcess(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
}

func prepareOwnedProcess(cmd *exec.Cmd) {
	prepareHiddenProcess(cmd)
	// uv and the venv's Python redirector can start child processes.
	// Own them before resuming so their children are born into the job.
	cmd.SysProcAttr.CreationFlags |= windows.CREATE_SUSPENDED
}

func resumeOwnedProcess(pid uint32) error {
	snapshot, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPTHREAD, 0)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(snapshot)
	row := windows.ThreadEntry32{Size: uint32(unsafe.Sizeof(windows.ThreadEntry32{}))}
	var thread uint32
	for err = windows.Thread32First(snapshot, &row); err == nil; err = windows.Thread32Next(snapshot, &row) {
		if row.OwnerProcessID == pid {
			if thread != 0 {
				return errors.New("the suspended parser did not have one primary thread")
			}
			thread = row.ThreadID
		}
	}
	if err != windows.ERROR_NO_MORE_FILES || thread == 0 {
		return errors.New("could not verify the suspended parser thread")
	}
	h, err := windows.OpenThread(windows.THREAD_SUSPEND_RESUME|windows.THREAD_QUERY_LIMITED_INFORMATION, false, thread)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(h)
	if actual, _, _ := kernel32.NewProc("GetProcessIdOfThread").Call(uintptr(h)); actual != uintptr(pid) {
		return errors.New("could not verify the parser thread owner")
	}
	if before, err := windows.ResumeThread(h); err != nil || before != 1 {
		return errors.New("could not resume the isolated parser")
	}
	return nil
}

func newProcessOwnership() (func(*os.Process) error, func(), error) {
	job, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return nil, nil, errors.New("could not create the private local parser session")
	}
	var limits windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION
	limits.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	_, err = windows.SetInformationJobObject(job, windows.JobObjectExtendedLimitInformation, uintptr(unsafe.Pointer(&limits)), uint32(unsafe.Sizeof(limits)))
	if err != nil {
		_ = windows.CloseHandle(job)
		return nil, nil, errors.New("could not set local parser cleanup policy")
	}
	return func(p *os.Process) error {
		h, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(p.Pid))
		if err != nil {
			return err
		}
		defer windows.CloseHandle(h)
		if err := windows.AssignProcessToJobObject(job, h); err != nil {
			return err
		}
		return resumeOwnedProcess(uint32(p.Pid))
	}, func() { _ = windows.CloseHandle(job) }, nil
}

type consentReader struct{ used bool }

func (r *consentReader) Read(b []byte) (int, error) {
	if r.used {
		return 0, io.EOF
	}
	r.used = true
	body := wide("CS2.AI needs one-time setup before it can parse local Counter-Strike demos. Download the pinned parser runtime and packages from GitHub and PyPI? No demo upload, billing, administrator access, or PATH changes.")
	title := wide(desktopProductName + " setup")
	choice, _, _ := messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x00000004|0x00000020|0x00000100)
	if choice != 6 {
		return copy(b, "N\n"), nil
	}
	return copy(b, "Y\n"), nil
}
func setupPrompt() io.Reader { return &consentReader{} }
func reportStartupError(err error) {
	if strings.Contains(err.Error(), "setup cancelled;") {
		return
	}
	body := wide(err.Error())
	title := wide(desktopProductName + " could not start")
	messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), 0x10)
}

type callback[T any] interface {
	invoke(uintptr, uintptr) uintptr
	distinct(T)
}
type bridge[T any] struct {
	f func(uintptr, uintptr) uintptr
}

func (b bridge[T]) invoke(a, c uintptr) uintptr { return b.f(a, c) }
func (b bridge[T]) distinct(T)                  {}
func registerEvent[T any](iid string) {
	combridge.RegisterVTable[combridge.IUnknown, callback[T]](iid, func(this, a, b uintptr) uintptr {
		return combridge.Resolve[callback[T]](this).invoke(a, b)
	})
}
func makeBridge[T any](f func(uintptr, uintptr) uintptr) *combridge.ComObject[callback[T]] {
	return combridge.New[callback[T]](bridge[T]{f})
}

type envTag struct{}
type ctrlTag struct{}
type startTag struct{}
type popupTag struct{}
type permissionTag struct{}
type downloadTag struct{}
type resourceTag struct{}
type loadedTag struct{}
type failedTag struct{}
type zoomTag struct{}

func init() {
	registerEvent[envTag](iidEnvironment)
	registerEvent[ctrlTag](iidController)
	registerEvent[startTag](iidNavigationStart)
	registerEvent[popupTag](iidNewWindow)
	registerEvent[permissionTag](iidPermission)
	registerEvent[downloadTag](iidDownload)
	registerEvent[resourceTag](iidResource)
	registerEvent[loadedTag](iidNavigationDone)
	registerEvent[failedTag](iidProcessFailed)
	registerEvent[zoomTag](iidZoomFactorChanged)
}
func guard[T any](obj uintptr, index int, f func(uintptr, uintptr) uintptr) error {
	h := makeBridge[T](f)
	defer h.Close()
	var token int64
	ret := slot(obj, index, h.Ref(), uintptr(unsafe.Pointer(&token)))
	if failed(ret) {
		return shortError("Could not register a WebView2 guard", ret)
	}
	return nil
}
func readCOMString(obj uintptr, index int) (string, bool) {
	var value *uint16
	hr := slot(obj, index, uintptr(unsafe.Pointer(&value)))
	if value != nil {
		defer coTaskFree.Call(uintptr(unsafe.Pointer(value)))
	}
	if failed(hr) || value == nil {
		return "", false
	}
	return windows.UTF16PtrToString(value), true
}

type windowState struct {
	titleBar                            nativeTitleBar
	zoom                                nativeZoomLock
	hwnd, status, env, controller, view uintptr
	policy                              localWindowPolicy
	startAddr                           string
	closing, loaded                     bool
	problem                             error
}

var activeWindow *windowState

func (s *windowState) fail(err error) uintptr {
	if s.problem == nil {
		s.problem = err
	}
	postMessage.Call(s.hwnd, wmWindowError, 0, 0)
	return 0
}
func (s *windowState) layout() {
	var box winRect
	n, _, _ := getClientRect.Call(s.hwnd, uintptr(unsafe.Pointer(&box)))
	if n == 0 {
		return
	}
	if s.controller != 0 {
		_ = slot(s.controller, slotControllerputBounds, uintptr(unsafe.Pointer(&box)))
	}
	if s.status != 0 {
		moveWindow.Call(s.status, 20, 18, uintptr(box.right-40), 40, 1)
	}
}

func (s *windowState) navigation(_, args uintptr) uintptr {
	u, ok := readCOMString(args, slotStartArgsgetUri)
	if !ok || !s.policy.navigation(u) {
		return slot(args, slotStartArgsputCancel, 1)
	}
	return 0
}
func (s *windowState) denyResource(_, args uintptr) uintptr {
	var request uintptr
	r := slot(args, slotResourceArgsgetRequest, uintptr(unsafe.Pointer(&request)))
	if !failed(r) && request != 0 {
		got, ok := readCOMString(request, slotRequestgetUri)
		_ = slot(request, 2)
		if ok && s.policy.resource(got) {
			return 0
		}
	}
	var response uintptr
	reason, headers := wide("Forbidden"), wide("Cache-Control: no-store\r\n")
	r = slot(s.env, slotEnvCreateWebResourceResponse, 0, 403, uintptr(unsafe.Pointer(reason)), uintptr(unsafe.Pointer(headers)), uintptr(unsafe.Pointer(&response)))
	if failed(r) || response == 0 {
		s.fail(errors.New("the native request guard could not deny a request; CS2.AI was closed"))
		return uintptr(windows.E_FAIL)
	}
	defer slot(response, 2)
	r = slot(args, slotResourceArgsputResponse, response)
	if failed(r) {
		s.fail(errors.New("the native request guard did not accept a denial; CS2.AI was closed"))
		return uintptr(windows.E_FAIL)
	}
	return 0
}
func (s *windowState) onEnv(result, env uintptr) uintptr {
	if s.closing {
		return 0
	}
	if failed(result) || env == 0 {
		return s.fail(errors.New("WebView2 could not start the private CS2.AI view. Check the installed Evergreen Runtime and reopen CS2.AI."))
	}
	s.env = env
	_ = slot(s.env, 1)
	h := makeBridge[ctrlTag](s.onController)
	defer h.Close()
	if r := slot(s.env, slotEnvCreateCoreWebView2Controller, s.hwnd, h.Ref()); failed(r) {
		return s.fail(shortError("WebView2 control", r))
	}
	return 0
}
func (s *windowState) onController(result, controller uintptr) uintptr {
	if s.closing {
		if controller != 0 {
			_ = slot(controller, slotControllerClose)
		}
		return 0
	}
	if failed(result) || controller == 0 {
		return s.fail(errors.New("WebView2 could not create the CS2.AI app window; check the installed Evergreen Runtime and reopen CS2.AI"))
	}
	s.controller = controller
	_ = slot(s.controller, 1)
	// The parent owns the startup canvas until guarded local navigation succeeds.
	if r := slot(s.controller, slotControllerputIsVisible, 0); failed(r) {
		return s.fail(shortError("Preparing the local app window", r))
	}
	if r := slot(s.controller, slotControllergetCoreWebView2, uintptr(unsafe.Pointer(&s.view))); failed(r) || s.view == 0 {
		return s.fail(errors.New("could not initialize the embedded WebView2 renderer"))
	}
	if err := s.protect(); err != nil {
		return s.fail(err)
	}
	s.zoom.attach(s.controller)
	s.layout()
	nav := wide(s.startAddr)
	if r := slot(s.view, slotViewNavigate, uintptr(unsafe.Pointer(nav))); failed(r) {
		return s.fail(shortError("Local app navigation", r))
	}
	return 0
}
func (s *windowState) protect() error {
	var settings uintptr
	r := slot(s.view, slotViewgetSettings, uintptr(unsafe.Pointer(&settings)))
	if failed(r) || settings == 0 {
		return errors.New("could not read WebView2 view settings")
	}
	defer slot(settings, 2)
	for _, p := range []int{slotSettingsputIsWebMessageEnabled, slotSettingsputAreDevToolsEnabled,
		slotSettingsputAreDefaultContextMenusEnabled, slotSettingsputAreHostObjectsAllowed, slotSettingsputIsStatusBarEnabled, slotSettingsputIsBuiltInErrorPageEnabled} {
		if r := slot(settings, p, 0); failed(r) {
			return shortError("Secure WebView2 settings", r)
		}
	}
	disableWebViewUserZoom(settings)
	if err := guard[startTag](s.view, slotViewaddNavigationStarting, s.navigation); err != nil {
		return err
	}
	if err := guard[startTag](s.view, slotViewaddFrameNavigationStarting, func(_, a uintptr) uintptr { return slot(a, slotStartArgsputCancel, 1) }); err != nil {
		return err
	}
	if err := guard[popupTag](s.view, slotViewaddNewWindowRequested, func(_, a uintptr) uintptr { return slot(a, slotWindowArgsputHandled, 1) }); err != nil {
		return err
	}
	if err := guard[permissionTag](s.view, slotViewaddPermissionRequested, func(_, a uintptr) uintptr { return slot(a, slotPermissionArgsputState, 2) }); err != nil {
		return err
	}
	if err := guard[resourceTag](s.view, slotViewaddWebResourceRequested, s.denyResource); err != nil {
		return err
	}
	filter := wide("*")
	if r := slot(s.view, slotViewAddWebResourceRequestedFilter, uintptr(unsafe.Pointer(filter)), 0); failed(r) {
		return shortError("Local WebView2 resource filter", r)
	}
	var view4 uintptr
	iid, err := windows.GUIDFromString(iidCoreView4)
	if err != nil {
		return err
	}
	if r := slot(s.view, 0, uintptr(unsafe.Pointer(&iid)), uintptr(unsafe.Pointer(&view4))); failed(r) || view4 == 0 {
		return errors.New("the installed WebView2 Runtime is missing the CS2.AI download guard")
	}
	defer slot(view4, 2)
	if err := guard[downloadTag](view4, slotView4addDownloadStarting, func(_, a uintptr) uintptr {
		if r := slot(a, slotDownloadArgsputCancel, 1); failed(r) {
			return r
		}
		return slot(a, slotDownloadArgsputHandled, 1)
	}); err != nil {
		return err
	}
	if err := guard[failedTag](s.view, slotViewaddProcessFailed, func(_, a uintptr) uintptr {
		return s.fail(errors.New("WebView2 stopped; close CS2.AI and reopen it"))
	}); err != nil {
		return err
	}
	return guard[loadedTag](s.view, slotViewaddNavigationCompleted, func(_, a uintptr) uintptr {
		if s.closing || s.loaded {
			return 0
		}
		var loaded int32
		r := slot(a, slotDoneArgsgetIsSuccess, uintptr(unsafe.Pointer(&loaded)))
		if !failed(r) && loaded != 0 {
			s.loaded = true
			killTimer.Call(s.hwnd, 1)
			if s.status != 0 {
				destroyWindow.Call(s.status)
				s.status = 0
			}
			if r := slot(s.controller, slotControllerputIsVisible, 1); failed(r) {
				return s.fail(shortError("Showing app window", r))
			}
		}
		return 0
	})
}
func (s *windowState) dispose() {
	if s.closing {
		return
	}
	s.closing = true
	s.zoom.detach(s.controller)
	for _, p := range []struct {
		obj   uintptr
		close bool
	}{{s.controller, true}, {s.view, false}, {s.env, false}} {
		if p.obj == 0 {
			continue
		}
		if p.close {
			_ = slot(p.obj, slotControllerClose)
		}
		_ = slot(p.obj, 2)
	}
	s.controller = 0
	s.view = 0
	s.env = 0
}

func appWindowProc(hwnd uintptr, msg uint32, w, l uintptr) uintptr {
	if result, handled := startupCanvasMessage(hwnd, msg, w); handled {
		return result
	}
	s := activeWindow
	if s != nil && (s.hwnd == 0 || s.hwnd == hwnd) {
		switch msg {
		case wmSysColorChange, wmSettingChange, wmThemeChanged:
			if s.hwnd != 0 && !s.closing {
				s.refreshTitleBar()
			}
			// Keep default Windows handling of theme and settings notices.
		case wmSize:
			if s.hwnd != 0 {
				s.layout()
			}
			return 0
		case wmParserEnded:
			if s.problem == nil {
				s.problem = errors.New("The CS2.AI local parser stopped. Reopen CS2.AI to retry.")
			}
			destroyWindow.Call(hwnd)
			return 0
		case wmTimer:
			if w == 1 && !s.loaded {
				s.problem = errors.New("the CS2.AI window did not load in time. Reopen CS2.AI and check WebView2 if this repeats.")
				destroyWindow.Call(hwnd)
			}
			return 0
		case wmWindowError, wmClose:
			destroyWindow.Call(hwnd)
			return 0
		case wmDestroy:
			killTimer.Call(hwnd, 1)
			s.dispose()
			postQuit.Call(0)
			return 0
		}
	}
	r, _, _ := defaultWindowProc.Call(hwnd, uintptr(msg), w, l)
	return r
}

func (d *platformDesktop) open(target string, parserDone <-chan struct{}, data string) error {
	policy, err := newLocalWindowPolicy(target)
	if err != nil {
		return err
	}
	if err = os.MkdirAll(data, 0700); err != nil {
		return errors.New("CS2.AI could not open its private WebView2 profile")
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if hr, _, _ := coInit.Call(0, 2); failed(hr) {
		return shortError("Starting desktop window COM", hr)
	}
	defer coUninit.Call()
	instance, _, _ := moduleHandle.Call(0)
	if instance == 0 {
		return errors.New("could not open the Windows app instance")
	}
	className := wide(desktopWindowClass)
	title := wide(desktopProductName)
	cursor, _, _ := loadCursor.Call(0, 32512)
	wc := winClass{proc: windows.NewCallback(appWindowProc), instance: instance, cursor: cursor, brush: 6, name: uintptr(unsafe.Pointer(className))}
	wc.size = uint32(unsafe.Sizeof(wc))
	if n, _, _ := registerClass.Call(uintptr(unsafe.Pointer(&wc))); n == 0 {
		return errors.New("could not register the CS2.AI desktop window")
	}
	s := &windowState{policy: policy, startAddr: target}
	activeWindow = s
	defer func() { activeWindow = nil }()
	hwnd, _, _ := createWindow.Call(0, uintptr(unsafe.Pointer(className)), uintptr(unsafe.Pointer(title)), wsOverlappedWindow|wsClipChildren, cwDefault, cwDefault, 1264, 856, 0, 0, instance, 0)
	if hwnd == 0 {
		return errors.New("could not create the CS2.AI desktop window")
	}
	s.hwnd = hwnd
	icons := attachWindowIcons(hwnd, instance)
	defer icons.release()
	// Theme the native caption before the first show, without redrawing controls.
	s.refreshTitleBar()
	defer func() {
		if !s.closing {
			destroyWindow.Call(hwnd)
		}
	}()
	s.status, _, _ = createWindow.Call(0, uintptr(unsafe.Pointer(wide("STATIC"))), uintptr(unsafe.Pointer(wide("Opening "+desktopProductName+"…"))), wsChild|wsVisible, 20, 18, 600, 40, hwnd, 0, instance, 0)
	showWindow.Call(hwnd, 1)
	updateWindow.Call(hwnd)
	ended := make(chan struct{})
	defer close(ended)
	go func() {
		select {
		case <-parserDone:
			postMessage.Call(hwnd, wmParserEnded, 0, 0)
		case <-ended:
		}
	}()
	if t, _, _ := setTimer.Call(hwnd, 1, 40000, 0); t == 0 {
		return errors.New("could not start the CS2.AI desktop readiness timer")
	}
	h := makeBridge[envTag](s.onEnv)
	defer h.Close()
	restoreCanvasEnv := prepareWebViewCanvas()
	defer restoreCanvasEnv()
	hr, _, _ := syscall.SyscallN(d.create, 0, uintptr(unsafe.Pointer(wide(data))), 0, h.Ref())
	if failed(hr) {
		return shortError("Starting the installed WebView2 Runtime", hr)
	}
	var m winMessage
	for {
		n, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(n) < 0 {
			return errors.New("the CS2.AI Windows message loop stopped unexpectedly")
		}
		if n == 0 {
			break
		}
		translateMessage.Call(uintptr(unsafe.Pointer(&m)))
		dispatchMessage.Call(uintptr(unsafe.Pointer(&m)))
	}
	return s.problem
}

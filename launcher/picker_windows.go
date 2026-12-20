//go:build windows

package main

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
	"unsafe"
)

const (
	coinitApartmentThreaded = 0x2
	clsctxInprocServer      = 0x1
	hresultCancelled        = 0x800704c7 // HRESULT_FROM_WIN32(ERROR_CANCELLED)
	sigdnFileSysPath        = 0x80058000
	fosNoChangeDir          = 0x00000008
	fosPickFolders          = 0x00000020
	fosForceFileSystem      = 0x00000040
	fosPathMustExist        = 0x00000800
	fosDontAddToRecent      = 0x02000000
)

var (
	clsidFileOpenDialog = syscall.GUID{Data1: 0xdc1c5a9c, Data2: 0xe88a, Data3: 0x4dde, Data4: [8]byte{0xa5, 0xa1, 0x60, 0xf8, 0x2a, 0x20, 0xae, 0xf7}}
	iidFileOpenDialog   = syscall.GUID{Data1: 0xd57c7288, Data2: 0xd4ad, Data3: 0x4768, Data4: [8]byte{0xbe, 0x02, 0x9d, 0x96, 0x95, 0x32, 0xd9, 0x60}}
)

// These vtables use the published IFileOpenDialog inheritance order from
// Microsoft shobjidl_core.h. The picker opens a native folder dialog only;
// it never scans, persists, or reads the selected folder itself.
type fileDialog struct {
	v *fileDialogMethods
}

type fileDialogMethods struct {
	queryInterface, addRef, release                                        uintptr
	show                                                                   uintptr
	setFileTypes, setFileTypeIndex, getFileTypeIndex                       uintptr
	advise, unadvise                                                       uintptr
	setOptions, getOptions                                                 uintptr
	setDefaultFolder, setFolder, getFolder, getCurrentSelection            uintptr
	setFileName, getFileName, setTitle, setOKButtonLabel, setFileNameLabel uintptr
	getResult                                                              uintptr
}

type shellItem struct {
	v *shellItemMethods
}

type shellItemMethods struct {
	queryInterface, addRef, release          uintptr
	bindToHandler, getParent, getDisplayName uintptr
}

func checkHRESULT(stage string, result uintptr) error {
	if int32(uint32(result)) < 0 {
		return fmt.Errorf("native folder picker %s failed (0x%08x)", stage, uint32(result))
	}
	return nil
}

func pickFolder() (string, bool, error) {
	// COM apartment initialization and release have to run on the same OS thread.
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	systemRoot := os.Getenv("SystemRoot")
	if !filepath.IsAbs(systemRoot) {
		return "", false, fmt.Errorf("Windows SystemRoot is unavailable")
	}
	ole := syscall.NewLazyDLL(filepath.Join(systemRoot, "System32", "ole32.dll"))
	init := ole.NewProc("CoInitializeEx")
	quit := ole.NewProc("CoUninitialize")
	create := ole.NewProc("CoCreateInstance")
	free := ole.NewProc("CoTaskMemFree")
	for _, proc := range []*syscall.LazyProc{init, quit, create, free} {
		if err := proc.Find(); err != nil {
			return "", false, fmt.Errorf("Windows folder dialog is unavailable")
		}
	}
	r, _, _ := init.Call(0, coinitApartmentThreaded)
	if err := checkHRESULT("initialization", r); err != nil {
		return "", false, err
	}
	defer quit.Call()

	var dialog *fileDialog
	r, _, _ = create.Call(uintptr(unsafe.Pointer(&clsidFileOpenDialog)), 0, clsctxInprocServer,
		uintptr(unsafe.Pointer(&iidFileOpenDialog)), uintptr(unsafe.Pointer(&dialog)))
	if err := checkHRESULT("creation", r); err != nil {
		return "", false, err
	}
	if dialog == nil {
		return "", false, fmt.Errorf("Windows returned no folder dialog")
	}
	defer syscall.SyscallN(dialog.v.release, uintptr(unsafe.Pointer(dialog)))

	var opts uint32
	r, _, _ = syscall.SyscallN(dialog.v.getOptions, uintptr(unsafe.Pointer(dialog)), uintptr(unsafe.Pointer(&opts)))
	if err := checkHRESULT("read options", r); err != nil {
		return "", false, err
	}
	opts |= fosNoChangeDir | fosPickFolders | fosForceFileSystem | fosPathMustExist | fosDontAddToRecent
	r, _, _ = syscall.SyscallN(dialog.v.setOptions, uintptr(unsafe.Pointer(dialog)), uintptr(opts))
	if err := checkHRESULT("set options", r); err != nil {
		return "", false, err
	}
	title, _ := syscall.UTF16PtrFromString(desktopProductName + " — Choose demo folder")
	r, _, _ = syscall.SyscallN(dialog.v.setTitle, uintptr(unsafe.Pointer(dialog)), uintptr(unsafe.Pointer(title)))
	if err := checkHRESULT("title", r); err != nil {
		return "", false, err
	}

	button, _ := syscall.UTF16PtrFromString("Choose folder")
	r, _, _ = syscall.SyscallN(dialog.v.setOKButtonLabel, uintptr(unsafe.Pointer(dialog)), uintptr(unsafe.Pointer(button)))
	if err := checkHRESULT("confirm button", r); err != nil {
		return "", false, err
	}
	// The Python server runs hidden and our picker process has no console.
	// Parent the common dialog to this launcher's top-level CS2.AI window
	// rather than to a console or another instance with the same caption.
	u := syscall.NewLazyDLL(filepath.Join(systemRoot, "System32", "user32.dll"))
	find, pidProc := u.NewProc("FindWindowExW"), u.NewProc("GetWindowThreadProcessId")
	var owner uintptr
	if find.Find() == nil && pidProc.Find() == nil {
		class, _ := syscall.UTF16PtrFromString(desktopWindowClass)
		owner = pickOwner(os.Getenv("BOBBY_LIBRARY_OWNER_PID"), func(after uintptr) uintptr {
			w, _, _ := find.Call(0, after, uintptr(unsafe.Pointer(class)), 0)
			return w
		}, func(w uintptr) uint32 {
			var pid uint32
			_, _, _ = pidProc.Call(w, uintptr(unsafe.Pointer(&pid)))
			return pid
		})
	}
	r, _, _ = syscall.SyscallN(dialog.v.show, uintptr(unsafe.Pointer(dialog)), owner)
	if uint32(r) == hresultCancelled {
		return "", false, nil
	}
	if err := checkHRESULT("show", r); err != nil {
		return "", false, err
	}

	var item *shellItem
	r, _, _ = syscall.SyscallN(dialog.v.getResult, uintptr(unsafe.Pointer(dialog)), uintptr(unsafe.Pointer(&item)))
	if err := checkHRESULT("get result", r); err != nil {
		return "", false, err
	}
	if item == nil {
		return "", false, fmt.Errorf("Windows returned no selected folder")
	}
	defer syscall.SyscallN(item.v.release, uintptr(unsafe.Pointer(item)))
	var path *uint16
	r, _, _ = syscall.SyscallN(item.v.getDisplayName, uintptr(unsafe.Pointer(item)), sigdnFileSysPath,
		uintptr(unsafe.Pointer(&path)))
	if err := checkHRESULT("get filesystem path", r); err != nil {
		return "", false, err
	}
	if path == nil {
		return "", false, fmt.Errorf("Windows returned an empty folder selection")
	}
	defer free.Call(uintptr(unsafe.Pointer(path)))

	// Windows caps filesystem paths at 32767 UTF-16 code units.
	var end int
	for end = 0; end < 32768; end++ {
		if *(*uint16)(unsafe.Add(unsafe.Pointer(path), uintptr(end)*2)) == 0 {
			break
		}
	}
	if end == 32768 {
		return "", false, fmt.Errorf("Windows returned an overlong folder selection")
	}
	result := syscall.UTF16ToString(unsafe.Slice(path, end))
	if !filepath.IsAbs(result) {
		return "", false, fmt.Errorf("Windows did not return an absolute filesystem path")
	}
	return result, true, nil
}

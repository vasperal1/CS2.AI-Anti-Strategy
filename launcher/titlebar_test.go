package main

import (
	"reflect"
	"testing"
)

type attributeRequest struct {
	attribute, value uint32
}

func TestTitleBarCOLORREFByteOrder(t *testing.T) {
	if got := colorref(0x12, 0x34, 0x56); got != 0x00563412 {
		t.Fatalf("wrong Win32 COLORREF byte order: %#08x", got)
	}
	if got := colorref(0x09, 0x09, 0x0b); got != 0x000b0909 {
		t.Fatalf("wrong CS2.AI caption COLORREF: %#08x", got)
	}
}

func TestTitleBarSetsExplicitWindows11ColorsOnlyOnce(t *testing.T) {
	var s nativeTitleBar
	var got []attributeRequest
	apply := func(hwnd uintptr, a, v uint32) bool {
		if hwnd != 23 {
			t.Fatalf("unexpected native window %d", hwnd)
		}
		got = append(got, attributeRequest{a, v})
		return true
	}
	s.refresh(23, true, false, apply)
	s.refresh(23, true, false, apply)
	want := []attributeRequest{{20, 1}, {35, 0x000b0909}, {36, 0x00fafafa}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestTitleBarDefersToHighContrastOrUnreadableSettingAtStartup(t *testing.T) {
	var s nativeTitleBar
	apply := func(uintptr, uint32, uint32) bool {
		t.Fatal("unexpected caption override while Windows owns appearance")
		return false
	}
	s.refresh(0, true, false, apply)
	s.refresh(23, false, false, apply)
	s.refresh(23, true, true, apply)
	s.refresh(23, true, false, nil)
	if s != (nativeTitleBar{}) {
		t.Fatalf("the defaults changed: %+v", s)
	}
}

func TestTitleBarReturnsToSystemWhenHighContrastChanges(t *testing.T) {
	var s nativeTitleBar
	var got []attributeRequest
	apply := func(_ uintptr, a, v uint32) bool {
		got = append(got, attributeRequest{a, v})
		return true
	}
	s.refresh(23, true, false, apply)
	got = nil
	s.refresh(23, true, true, apply)
	s.refresh(23, true, true, apply)
	want := []attributeRequest{{36, 0xffffffff}, {35, 0xffffffff}, {20, 0}}
	if !reflect.DeepEqual(got, want) || s != (nativeTitleBar{}) {
		t.Fatalf("got %v and %+v, want %v and defaults", got, s, want)
	}
	got = nil
	s.refresh(23, true, false, apply)
	if len(got) != 3 || !s.caption || !s.text {
		t.Fatalf("normal mode did not resume: %v %+v", got, s)
	}
}

func TestTitleBarGracefullyHandlesUnsupportedCaption(t *testing.T) {
	var s nativeTitleBar
	var got []attributeRequest
	s.refresh(23, true, false, func(_ uintptr, a, v uint32) bool {
		got = append(got, attributeRequest{a, v})
		return a == 20
	})
	want := []attributeRequest{{20, 1}, {35, 0x000b0909}}
	if !reflect.DeepEqual(got, want) || !s.immersive || s.caption || s.text {
		t.Fatalf("unexpected downlevel behavior: %v %+v", got, s)
	}
}

func TestTitleBarRollsBackCaptionIfTextColorIsRejected(t *testing.T) {
	var s nativeTitleBar
	var got []attributeRequest
	s.refresh(23, true, false, func(_ uintptr, a, v uint32) bool {
		got = append(got, attributeRequest{a, v})
		return a != 36
	})
	want := []attributeRequest{{20, 1}, {35, 0x000b0909}, {36, 0x00fafafa}, {35, 0xffffffff}}
	if !reflect.DeepEqual(got, want) || s.caption || s.text {
		t.Fatalf("unknown text left a caption override: %v %+v", got, s)
	}
}

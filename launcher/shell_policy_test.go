package main

import (
	"strings"
	"testing"
)

func TestLockedLocalWindow(t *testing.T) {
	good := "http://127.0.0.1:48230/"
	secret := strings.Repeat("a", 64)
	p, e := newLocalWindowPolicy(good + "#bobby_token=" + secret)
	if e != nil {
		t.Fatal(e)
	}
	for _, a := range []string{good, good + "index.html", good + "#bobby_token=" + secret} {
		if !p.navigation(a) {
			t.Error("failed app entry", a)
		}
	}
	for _, a := range []string{good + "?x=1", good + "api/health", good + "#x", good + "#bobby_token=" + strings.Repeat("b", 64),
		"http://127.0.0.1:48231/", "http://localhost:48230/", "https://setpos.gg", "file:///C:/Windows",
		"http://127.0.0.1:48230@example.invalid/", "http://127.0.0.1:48230.bad/"} {
		if p.navigation(a) {
			t.Error("permitted non-application navigation", a)
		}
	}
	for _, a := range []string{good + "web.js", good + "api/scout", good + "api/library/pick", "blob:" + good + "26726583-1a6c-4a17-a95c-1194b7a05422"} {
		if !p.resource(a) {
			t.Error("rejected an app resource", a)
		}
	}
	for _, a := range []string{"https://setpos.gg", "file:///C:/Windows", "data:image/png;base64,x", "blob:https://example.invalid/a",
		"http://127.0.0.1:48231/", good + "?x=1", "blob:" + good + "fake"} {
		if p.resource(a) {
			t.Error("accepted a foreign resource", a)
		}
	}
	for _, a := range []string{good, good + "#bobby_token=" + secret + "x", good + "#bobby_token=%61" + secret[:63],
		strings.Replace(good, "48230", "0", 1) + "#bobby_token=" + secret, "https://127.0.0.1:48230/#bobby_token=" + secret} {
		if _, err := newLocalWindowPolicy(a); err == nil {
			t.Error("accepted malformed session target", a)
		}
	}
}

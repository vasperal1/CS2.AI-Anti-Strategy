package main

import (
	"os"
	"regexp"
	"strconv"
	"testing"
)

func TestStartupCanvasUsesEffectiveWorkbenchColors(t *testing.T) {
	css, err := os.ReadFile("../web/styles.css")
	if err != nil {
		t.Fatal(err)
	}
	for token, expect := range map[string]uint32{"bg": workbenchBackground, "ink": workbenchForeground} {
		pattern := regexp.MustCompile("--" + token + `:\s*#([0-9a-fA-F]{6})\s*;`)
		hits := pattern.FindAllSubmatch(css, -1)
		if len(hits) == 0 {
			t.Fatalf("missing CSS token %s", token)
		}
		rgb, err := strconv.ParseUint(string(hits[len(hits)-1][1]), 16, 24)
		if err != nil || colorref(uint8(rgb>>16), uint8(rgb>>8), uint8(rgb)) != expect {
			t.Fatalf("native %s canvas no longer matches current workbench color", token)
		}
	}
	for _, choice := range []struct{ known, contrast, custom bool }{{false, false, false}, {false, true, false}, {true, true, false}, {true, false, true}} {
		if customStartupPalette(choice.known, choice.contrast) != choice.custom {
			t.Fatalf("wrong canvas palette %+v", choice)
		}
	}
}
func TestWebViewCanvasUsesScopedTransparentDefault(t *testing.T) {
	t.Setenv(webViewCanvasEnv, "guard")
	if err := os.Unsetenv(webViewCanvasEnv); err != nil {
		t.Fatal(err)
	}
	restore := prepareWebViewCanvas()
	if got := os.Getenv(webViewCanvasEnv); got != "00000000" {
		t.Fatalf("unexpected ARGB default %q", got)
	}
	restore()
	if _, ok := os.LookupEnv(webViewCanvasEnv); ok {
		t.Fatal("canvas override survived the window lifetime")
	}
}
func TestWebViewCanvasRespectsExplicitOwnerPreference(t *testing.T) {
	for _, input := range []string{"", "FF123456"} {
		t.Setenv(webViewCanvasEnv, input)
		restore := prepareWebViewCanvas()
		restore()
		if got, ok := os.LookupEnv(webViewCanvasEnv); !ok || got != input {
			t.Fatal("inherited background was changed")
		}
	}
}

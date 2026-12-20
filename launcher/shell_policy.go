package main

import (
	"errors"
	"net/url"
	"regexp"
)

const nativeEdition = "bobby-desktop-w1"

var validSessionToken = regexp.MustCompile("^[a-f0-9]{64}$")
var blobAsset = regexp.MustCompile("^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$")

type localWindowPolicy struct{ origin, fragment string }

func newLocalWindowPolicy(target string) (localWindowPolicy, error) {
	u, err := url.Parse(target)
	if err != nil || u.User != nil || u.Path != "/" || u.RawPath != "" || u.RawQuery != "" || u.ForceQuery ||
		!validSessionToken.MatchString(fragmentToken(u.Fragment)) || u.RawFragment != "" {
		return localWindowPolicy{}, errors.New("invalid local desktop session address")
	}
	addr, ok := serverURL("Bobby Scout · " + u.Scheme + "://" + u.Host + "/")
	if !ok || target != addr+"#"+u.Fragment {
		return localWindowPolicy{}, errors.New("local desktop session address did not match the parser")
	}
	return localWindowPolicy{addr[:len(addr)-1], u.Fragment}, nil
}

func fragmentToken(v string) string {
	const key = "bobby_token="
	if len(v) <= len(key) || v[:len(key)] != key {
		return ""
	}
	return v[len(key):]
}

func (p localWindowPolicy) navigation(target string) bool {
	// The only pages are the app entry, its same-document fragments, and reload.
	// No parsing of arbitrary authorities can broaden that scope.
	return target == p.origin+"/" || target == p.origin+"/index.html" ||
		target == p.origin+"/#"+p.fragment || target == p.origin+"/index.html#"+p.fragment
}

func (p localWindowPolicy) resource(target string) bool {
	u, err := url.Parse(target)
	if err != nil || u.User != nil || u.Fragment != "" || u.RawQuery != "" || u.ForceQuery {
		return false
	}
	if u.Scheme == "blob" {
		pre := p.origin + "/"
		return len(u.Opaque) > len(pre) && u.Opaque[:len(pre)] == pre && blobAsset.MatchString(u.Opaque[len(pre):])
	}
	return u.Scheme+"://"+u.Host == p.origin && u.Path != "" && u.Opaque == ""
}

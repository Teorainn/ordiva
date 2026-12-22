//go:build linux || windows || (darwin && !ios)

package main

import (
	"errors"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"unicode"

	"ordiva/internal/host"
)

func TestExclusiveProfile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "群岛.lock")
	open := func() *os.File {
		f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0600)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { f.Close() })
		return f
	}
	first, other := open(), open()
	if err := lockProfile(first); err != nil {
		t.Fatal(err)
	}
	if err := lockProfile(other); !lockBusy(err) {
		t.Fatalf("expected lock conflict, got %v", err)
	}
	if err := first.Close(); err != nil {
		t.Fatal(err)
	}
	if err := lockProfile(other); err != nil {
		t.Fatal(err)
	}
}

func TestLaunchURL(t *testing.T) {
	link := "http://127.0.0.1:12345/#host=" + strings.Repeat("a", 48)
	if !launchURL.MatchString(link) {
		t.Fatal("valid launcher rejected")
	}
	for _, invalid := range []string{link + "\n", link + "?x", "file:///test", strings.Replace(link, ":12345", ":12345@example.org", 1)} {
		if launchURL.MatchString(invalid) {
			t.Fatal("invalid launcher accepted")
		}
	}
}

func TestBrowserOrigin(t *testing.T) {
	dir := t.TempDir()
	preferred := filepath.Join(dir, "browser.port")
	listen := func() *net.TCPAddr {
		ln, err := host.BrowserListener(dir, 0)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { ln.Close() })
		addr := ln.Addr().(*net.TCPAddr)
		if addr.IP.String() != "127.0.0.1" || addr.Port < 1024 {
			t.Fatal(addr)
		}
		return addr
	}
	first, err := host.BrowserListener(dir, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer first.Close()
	original := first.Addr().String()
	if listen().String() == original {
		t.Fatal("busy preference should fall back")
	}
	if ln, err := host.BrowserListener(dir, first.Addr().(*net.TCPAddr).Port); err == nil {
		ln.Close()
		t.Fatal("explicit busy port should fail")
	}
	if err = first.Close(); err != nil {
		t.Fatal(err)
	}
	if got := listen().String(); got != original {
		t.Fatalf("reopened at %s, want %s", got, original)
	}
	for _, v := range []string{"0.0.0.0:8000", "-1", "80", "70000", ""} {
		if err = os.WriteFile(preferred, []byte(v), 0600); err != nil {
			t.Fatal(err)
		}
		got := listen()
		raw, err := os.ReadFile(preferred)
		if err != nil || string(raw) != strconv.Itoa(got.Port) {
			t.Fatal("invalid preference was not replaced")
		}
	}
}

func TestLaunchMessage(t *testing.T) {
	for _, err := range []error{errNoClient, errBusy, errors.Join(errOpen, errors.New("private OS detail")), &net.OpError{Op: "listen"}, errors.New("private OS detail")} {
		for _, zh := range []bool{true, false} {
			msg := launchMessage(err, zh)
			hasHan := strings.IndexFunc(msg, func(r rune) bool { return unicode.Is(unicode.Han, r) }) >= 0
			if msg == "" || hasHan != zh || strings.Contains(msg, "private OS detail") {
				t.Fatal(msg)
			}
		}
	}
}

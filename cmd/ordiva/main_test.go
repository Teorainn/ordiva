//go:build linux || windows

package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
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

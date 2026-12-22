//go:build linux || (darwin && !ios)

package main

import "testing"

func TestMessageLocale(t *testing.T) {
	t.Setenv("LC_ALL", "")
	t.Setenv("LC_MESSAGES", "")
	t.Setenv("LANG", "zh_CN.UTF-8")
	if !chineseUI() {
		t.Fatal("Chinese UI not selected")
	}
	t.Setenv("LC_MESSAGES", "en_US.UTF-8")
	if chineseUI() {
		t.Fatal("LC_MESSAGES must override LANG")
	}
	t.Setenv("LC_ALL", "zh-Hans")
	if !chineseUI() {
		t.Fatal("LC_ALL must override LC_MESSAGES")
	}
}

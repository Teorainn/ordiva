//go:build linux || (darwin && !ios)

package main

import (
	"errors"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"syscall"
)

func lockProfile(f *os.File) error {
	return syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
}

func lockBusy(err error) bool { return errors.Is(err, syscall.EWOULDBLOCK) }

func launch(link string) error {
	opener := "xdg-open"
	if runtime.GOOS == "darwin" {
		opener = "/usr/bin/open"
	}
	cmd := exec.Command(opener, link)
	if err := cmd.Start(); err != nil {
		return err
	}
	go cmd.Wait()
	return nil
}

func chineseUI() bool {
	for _, key := range []string{"LC_ALL", "LC_MESSAGES", "LANG"} {
		if v := os.Getenv(key); v != "" {
			return strings.HasPrefix(strings.ToLower(v), "zh")
		}
	}
	return false
}

func showError(message string) {
	if runtime.GOOS == "darwin" {
		_ = exec.Command("/usr/bin/osascript", "-e", "on run argv", "-e",
			`display alert "Ordiva" message (item 1 of argv) as critical`, "-e", "end run", message).Run()
	} else if os.Getenv("DISPLAY") != "" {
		_ = exec.Command("xmessage", "-center", "Ordiva · "+message).Run()
	}
}

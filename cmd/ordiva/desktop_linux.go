package main

import (
	"errors"
	"os"
	"os/exec"
	"strings"
	"syscall"
)

func lockProfile(f *os.File) error {
	return syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
}

func lockBusy(err error) bool { return errors.Is(err, syscall.EWOULDBLOCK) }

func launch(link string) error {
	cmd := exec.Command("xdg-open", link)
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
	if os.Getenv("DISPLAY") != "" {
		_ = exec.Command("xmessage", "-center", "Ordiva · "+message).Run()
	}
}

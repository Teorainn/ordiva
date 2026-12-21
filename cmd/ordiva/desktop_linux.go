package main

import (
	"errors"
	"os"
	"os/exec"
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

func showError(err error) {
	if os.Getenv("DISPLAY") != "" {
		_ = exec.Command("xmessage", "-center", "Ordiva · "+err.Error()).Run()
	}
}

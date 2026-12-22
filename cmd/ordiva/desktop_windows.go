package main

import (
	"errors"
	"os"
	"strings"

	"golang.org/x/sys/windows"
)

func lockProfile(f *os.File) error {
	return windows.LockFileEx(windows.Handle(f.Fd()), windows.LOCKFILE_EXCLUSIVE_LOCK|windows.LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &windows.Overlapped{})
}

func lockBusy(err error) bool { return errors.Is(err, windows.ERROR_LOCK_VIOLATION) }

func launch(link string) error {
	url, err := windows.UTF16PtrFromString(link)
	if err != nil {
		return err
	}
	return windows.ShellExecute(0, nil, url, nil, nil, windows.SW_SHOWNORMAL)
}

func chineseUI() bool {
	names, err := windows.GetUserPreferredUILanguages(windows.MUI_LANGUAGE_NAME)
	return err == nil && len(names) > 0 && strings.HasPrefix(strings.ToLower(names[0]), "zh")
}

func showError(text string) {
	message, _ := windows.UTF16PtrFromString(text)
	title, _ := windows.UTF16PtrFromString("Ordiva")
	_, _ = windows.MessageBox(0, message, title, windows.MB_ICONERROR)
}

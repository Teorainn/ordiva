//go:build linux || windows

// Ordiva starts a local Host and opens its graphical control panel. Closing
// a browser tab cannot stop the world. The Host menu provides a clean exit.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"strconv"
	"syscall"
	"time"

	"ordiva/internal/host"
	"ordiva/internal/ui"
)

// A second launch reads a local file. Never pass arbitrary file contents to
// the desktop URL handler, even if a profile was copied from another machine.
var launchURL = regexp.MustCompile(`^http://127[.]0[.]0[.]1:[0-9]{1,5}/#host=[a-f0-9]{48}$`)

func main() {
	if err := run(); err != nil {
		log.Print(err)
		showError(err)
		os.Exit(1)
	}
}
func run() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	data := flag.String("data", filepath.Join(filepath.Dir(exe), "Ordiva-data"), "save directory")
	port := flag.Int("port", 0, "loopback port")
	noBrowser := flag.Bool("headless", false, "skip desktop open")
	flag.Parse()
	if !ui.Ready() {
		return errors.New("请先构建浏览器客户端")
	}
	if err = os.MkdirAll(*data, 0700); err != nil {
		return err
	}
	lock, err := os.OpenFile(filepath.Join(*data, "host.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return err
	}
	defer lock.Close()
	address := filepath.Join(*data, "launcher")
	if err = lockProfile(lock); err != nil {
		if !lockBusy(err) {
			return fmt.Errorf("无法锁定存档目录 · %w", err)
		}
		b, err := os.ReadFile(address)
		if err == nil && !*noBrowser && launchURL.Match(b) {
			return launch(string(b))
		}
		return errors.New("该存档目录有 Host 正在运行")
	}
	s, err := host.Start(*data, nil)
	if err != nil {
		return err
	}
	defer s.Close()
	ln, err := profileListener(*data, *port)
	if err != nil {
		return err
	}
	defer ln.Close()
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	s.Stop = stop
	server := host.HTTPServer(s.Handler(true))
	result := make(chan error, 1)
	go func() { result <- server.Serve(ln) }()
	go s.Ticker(ctx)
	link := s.URL(ln.Addr().String())
	if err = os.WriteFile(address, []byte(link), 0600); err != nil {
		return err
	}
	defer os.Remove(address)
	if !*noBrowser {
		if err := launch(link); err != nil {
			return err
		}
	}
	select {
	case <-ctx.Done():
		end, cancel := context.WithTimeout(context.Background(), 4*time.Second)
		defer cancel()
		return server.Shutdown(end)
	case err := <-result:
		if errors.Is(err, http.ErrServerClosed) {
			return nil
		}
		return err
	}
}

// Browser-local encrypted profiles and preferences are scoped to the origin.
// Remember only the automatically selected port. Never reuse the launch secret
// or an address from disk. If the port is busy, leave the preference intact.
func profileListener(directory string, port int) (net.Listener, error) {
	listen := func(p int) (net.Listener, error) {
		return net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", p))
	}
	if port != 0 {
		return listen(port)
	}
	path := filepath.Join(directory, "browser.port")
	if raw, err := os.ReadFile(path); err == nil {
		if saved, err := strconv.ParseUint(string(raw), 10, 16); err == nil && saved >= 1024 {
			if ln, err := listen(int(saved)); err == nil {
				return ln, nil
			}
			return listen(0)
		}
	}
	ln, err := listen(0)
	if err != nil {
		return nil, err
	}
	// Preferences are optional. A read-only preference file must not prevent play.
	_ = os.WriteFile(path, []byte(strconv.Itoa(ln.Addr().(*net.TCPAddr).Port)), 0600)
	return ln, nil
}

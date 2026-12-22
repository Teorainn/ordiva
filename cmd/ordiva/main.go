//go:build linux || windows || (darwin && !ios)

// Ordiva starts a local Host and opens its graphical control panel. Closing
// a browser tab cannot stop the world. The Host menu provides a clean exit.
package main

import (
	"context"
	"errors"
	"flag"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"syscall"
	"time"

	"ordiva/internal/host"
	"ordiva/internal/ui"
)

// A second launch reads a local file. Never pass arbitrary file contents to
// the desktop URL handler, even if a profile was copied from another machine.
var launchURL = regexp.MustCompile(`^http://127[.]0[.]0[.]1:[0-9]{1,5}/#host=[a-f0-9]{48}$`)

var (
	errNoClient = errors.New("build the browser client before starting Ordiva")
	errBusy     = errors.New("this save directory is already in use")
	errOpen     = errors.New("could not open the default browser")
)

// The launcher may fail before a browser (and its preferred language)
// exists. Show localized instructions, and keep raw OS errors in the log.
func launchMessage(err error, zh bool) string {
	local := func(cn, en string) string {
		if zh {
			return cn
		}
		return en
	}
	var op *net.OpError
	switch {
	case errors.Is(err, errNoClient):
		return local("请先构建浏览器客户端。", "Build the browser client before starting Ordiva.")
	case errors.Is(err, errBusy):
		return local("已有主机正在使用这个存档目录。", "A host is already using this save directory.")
	case errors.Is(err, errOpen):
		return local("无法打开默认浏览器。请检查系统浏览器设置。", "Cannot open the default browser. Check your browser settings.")
	case errors.As(err, &op):
		return local("无法启动本机服务。请检查本机端口是否可用。", "Cannot start the local service. Check that the local port is available.")
	default:
		return local("无法启动群岛。请检查存档目录的读写权限和可用空间。", "Cannot start Ordiva. Check save directory permissions and available space.")
	}
}

func openBrowser(link string) error {
	if err := launch(link); err != nil {
		return errors.Join(errOpen, err)
	}
	return nil
}

func main() {
	if err := run(); err != nil {
		log.Print(err)
		showError(launchMessage(err, chineseUI()))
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
		return errNoClient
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
			return err
		}
		b, err := os.ReadFile(address)
		if err == nil && !*noBrowser && launchURL.Match(b) {
			return openBrowser(string(b))
		}
		return errBusy
	}
	s, err := host.Start(*data, nil)
	if err != nil {
		return err
	}
	defer s.Close()
	ln, err := host.BrowserListener(*data, *port)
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
		if err := openBrowser(link); err != nil {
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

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
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"ordiva/internal/host"
	"ordiva/internal/ui"
)

func launch(link string) error {
	cmd := exec.Command("xdg-open", link)
	if err := cmd.Start(); err != nil {
		return err
	}
	go cmd.Wait()
	return nil
}
func main() {
	if err := run(); err != nil {
		log.Print(err)
		if os.Getenv("DISPLAY") != "" {
			_ = exec.Command("xmessage", "-center", "Ordiva · "+err.Error()).Run()
		}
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
	if err = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		b, err := os.ReadFile(address)
		if err == nil && !*noBrowser && strings.HasPrefix(string(b), "http://127.0.0.1:") {
			return launch(string(b))
		}
		return errors.New("该存档目录有 Host 正在运行")
	}
	s, err := host.Start(*data, nil)
	if err != nil {
		return err
	}
	defer s.Close()
	ln, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", *port))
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

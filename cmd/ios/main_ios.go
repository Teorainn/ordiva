// Ordiva's iOS app owns a private loopback Host for its WKWebView.
// The application support directory survives updates to the signed bundle.
package main

import "C"

import (
	"context"
	"time"

	"ordiva/internal/host"
	"ordiva/internal/ui"
)

//export OrdivaStart
func OrdivaStart(dir *C.char) *C.char {
	if !ui.Ready() {
		return nil
	}
	directory := C.GoString(dir)
	s, err := host.Start(directory, nil)
	if err != nil {
		return nil
	}
	ln, err := host.BrowserListener(directory, 0)
	if err != nil {
		s.Close()
		return nil
	}
	ctx, cancel := context.WithCancel(context.Background())
	s.Stop = cancel
	srv := host.HTTPServer(s.Handler(true))
	go s.Ticker(ctx)
	go func() { defer cancel(); _ = srv.Serve(ln) }()
	go func() {
		<-ctx.Done()
		end, done := context.WithTimeout(context.Background(), 4*time.Second)
		defer done()
		_ = srv.Shutdown(end)
		_ = s.Close()
	}()
	return C.CString(s.URL(ln.Addr().String()))
}

func main() {}

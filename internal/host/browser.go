//go:build linux || windows || darwin || ios

package host

import (
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strconv"
)

// BrowserListener keeps browser-local encrypted profiles and preferences on the same origin.
// Remember only the automatically selected port. Never reuse the launch secret
// or an address from disk. If the port is busy, leave the preference intact.
func BrowserListener(directory string, port int) (net.Listener, error) {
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

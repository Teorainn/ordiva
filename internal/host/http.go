package host

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/gorilla/websocket"
	"ordiva/internal/sim"
	"ordiva/internal/ui"
)

func send(w http.ResponseWriter, n int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(n)
	_ = json.NewEncoder(w).Encode(v)
}
func read(w http.ResponseWriter, r *http.Request, v any) bool {
	if r.Header.Get("Content-Type") != "application/json" {
		send(w, 415, sim.No("需要 JSON 请求"))
		return false
	}
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 65536))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil || !errors.Is(dec.Decode(new(any)), io.EOF) {
		send(w, 400, sim.No("请求结构不匹配"))
		return false
	}
	return true
}
func auth(r *http.Request) string {
	return strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
}
func (s *Server) authorized(key string, local bool) *Session {
	u := s.sessions[key]
	if u == nil || !local && u.Host {
		return nil
	}
	return u
}
func correctOrigin(r *http.Request) bool {
	o := r.Header.Get("Origin")
	if o == "" {
		return true
	}
	v, err := url.Parse(o)
	return err == nil && v.Host == r.Host && (v.Scheme == "http" || v.Scheme == "https")
}
func (s *Server) Handler(local bool) http.Handler {
	mux := http.NewServeMux()
	mux.Handle("GET /", ui.Handler())
	mux.HandleFunc("POST /api/join", func(w http.ResponseWriter, r *http.Request) {
		var req JoinRequest
		if !read(w, r, &req) {
			return
		}
		if local && req.Code == s.boot {
			send(w, 200, map[string]string{"Key": s.NewHost()})
			return
		}
		key, err := s.join(req)
		if err != nil {
			send(w, 403, sim.No(err.Error()))
			return
		}
		send(w, 200, map[string]string{"Key": key})
	})
	mux.HandleFunc("GET /api/state", func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		u := s.authorized(auth(r), local)
		if u == nil {
			s.mu.Unlock()
			send(w, 401, sim.No("需要重新加入"))
			return
		}
		view := s.snapshot(u, 100)
		s.mu.Unlock()
		send(w, 200, view)
	})
	mux.HandleFunc("GET /api/interfaces", func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		u := s.authorized(auth(r), local)
		allowed := local && u != nil && u.Host && s.worlds[u.World].World.Mode == "network"
		s.mu.Unlock()
		if !allowed {
			send(w, 403, sim.No("仅联机世界的本机 Host 可以选择网卡"))
			return
		}
		send(w, 200, privateIPs())
	})
	mux.HandleFunc("GET /api/report", func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		u := s.authorized(auth(r), local)
		if u == nil {
			s.mu.Unlock()
			send(w, 401, sim.No("会话已结束"))
			return
		}
		view := s.snapshot(u, 0)
		if view.Lobby != nil {
			view.Lobby.Codes = nil
			view.Lobby.Address = ""
		}
		view.Worlds = nil
		view.Model = ""
		view.Marks = nil
		s.mu.Unlock()
		send(w, 200, view)
	})
	mux.HandleFunc("POST /api/action", func(w http.ResponseWriter, r *http.Request) {
		var req Request
		if !read(w, r, &req) {
			return
		}
		key := auth(r)
		s.mu.Lock()
		u := s.authorized(key, local)
		s.mu.Unlock()
		if u == nil {
			send(w, 401, sim.No("会话已结束"))
			return
		}
		send(w, 200, s.Act(key, req))
	})
	mux.HandleFunc("POST /api/leave", func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		defer s.mu.Unlock()
		key := auth(r)
		u := s.authorized(key, local)
		if u == nil {
			send(w, 401, sim.No("会话已结束"))
			return
		}
		if !u.Host && s.LAN != nil {
			delete(s.LAN.Seats, u.Player)
			s.LAN.Codes[u.Player] = strings.ToUpper(uid(6))
		}
		delete(s.sessions, key)
		s.signal("*")
		send(w, 200, sim.Yes("已退出"))
	})
	if local {
		mux.HandleFunc("POST /api/stop", func(w http.ResponseWriter, r *http.Request) {
			s.mu.Lock()
			u := s.sessions[auth(r)]
			ok := u != nil && u.Host
			s.mu.Unlock()
			if !ok || s.Stop == nil {
				send(w, 403, sim.No("仅 Host 可结束"))
				return
			}
			send(w, 200, sim.Yes("已保存并退出"))
			s.Stop()
		})
		mux.HandleFunc("POST /api/model", s.modelAction)
		mux.HandleFunc("GET /api/checks", s.checks)
	}
	mux.HandleFunc("GET /api/stream", func(w http.ResponseWriter, r *http.Request) { s.stream(w, r, local) })
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; connect-src 'self' ws: wss:; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
		if !correctOrigin(r) {
			send(w, 403, sim.No("只接受同源操作"))
			return
		}
		if !local {
			host, _, err := net.SplitHostPort(r.RemoteAddr)
			ip := net.ParseIP(host)
			if err != nil || ip == nil || !ip.IsPrivate() && !ip.IsLoopback() {
				send(w, 403, sim.No("仅供局域网使用"))
				return
			}
		}
		mux.ServeHTTP(w, r)
	})
}

// A WebSocket carries only invalidations. Authenticated HTTP reads assemble
// fresh projections, so changing observers never reuses a privileged delta.
func (s *Server) stream(w http.ResponseWriter, r *http.Request, local bool) {
	upgrader := websocket.Upgrader{CheckOrigin: correctOrigin}
	sock, err := upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	defer sock.Close()
	sock.SetReadLimit(192)
	_ = sock.SetReadDeadline(time.Now().Add(6 * time.Second))
	_, buf, err := sock.ReadMessage()
	if err != nil {
		return
	}
	key := string(buf)
	ch := make(chan string, 2)
	s.mu.Lock()
	if s.authorized(key, local) == nil {
		s.mu.Unlock()
		_ = sock.WriteMessage(websocket.TextMessage, []byte("end"))
		return
	}
	s.subscribers[ch] = struct{}{}
	s.mu.Unlock()
	defer func() { s.mu.Lock(); delete(s.subscribers, ch); s.mu.Unlock() }()
	_ = sock.SetReadDeadline(time.Time{})
	done := make(chan struct{})
	go func() {
		defer close(done)
		for {
			if _, _, err := sock.ReadMessage(); err != nil {
				return
			}
		}
	}()
	pulse := time.NewTicker(12 * time.Second)
	defer pulse.Stop()
	select {
	case ch <- "*":
	default:
	}
	for {
		var world string
		select {
		case <-done:
			return
		case <-pulse.C:
			world = "ping"
		case world = <-ch:
		}
		s.mu.Lock()
		u := s.authorized(key, local)
		allowed := u != nil && (world == "*" || world == "ping" || u.World == world)
		s.mu.Unlock()
		_ = sock.SetWriteDeadline(time.Now().Add(5 * time.Second))
		if u == nil {
			_ = sock.WriteMessage(websocket.TextMessage, []byte("end"))
			return
		}
		if !allowed {
			continue
		}
		label := "changed"
		if world == "ping" {
			label = "ping"
		}
		if err := sock.WriteMessage(websocket.TextMessage, []byte(label)); err != nil {
			return
		}
	}
}
func (s *Server) checks(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	u := s.sessions[auth(r)]
	ok := u != nil && u.Host && u.Debug
	s.mu.Unlock()
	if !ok {
		send(w, 403, sim.No("需要 Host 调试权限"))
		return
	}
	send(w, 200, sim.Checks(r.URL.Query().Get("id")))
}
func (s *Server) URL(addr string) string { return fmt.Sprintf("http://%s/#host=%s", addr, s.boot) }

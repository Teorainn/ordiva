package host

import (
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"strings"
	"time"

	"ordiva/internal/sim"
)

type Lobby struct {
	ID, Address string
	LocalOnly   bool
	Occupied    map[string]bool
	Codes       map[string]string `json:",omitempty"`
}
type Party struct {
	World, ID, Address string
	LocalOnly          bool
	Codes              map[string]string
	Seats              map[string]string
	server             *http.Server
}

// Only local RFC1918 adapter addresses are selectable. This does not scan
// the network. The list is never included in a world, guest view or export.
func privateIPs() []string {
	addrs := []string{}
	ifs, err := net.Interfaces()
	if err != nil {
		return addrs
	}
	for _, iface := range ifs {
		if iface.Flags&net.FlagUp == 0 || iface.Flags&net.FlagLoopback != 0 {
			continue
		}
		ips, _ := iface.Addrs()
		for _, addr := range ips {
			prefix, err := netip.ParsePrefix(addr.String())
			if err == nil && prefix.Addr().IsPrivate() && prefix.Addr().Is4() {
				addrs = append(addrs, prefix.Addr().String())
			}
		}
	}
	return addrs
}
func (s *Server) lobby(host bool) *Lobby {
	p := s.LAN
	l := &Lobby{ID: p.ID, Address: p.Address, LocalOnly: p.LocalOnly, Occupied: map[string]bool{"p1": true}}
	for player := range p.Seats {
		l.Occupied[player] = true
	}
	if host {
		l.Codes = map[string]string{}
		for id, code := range p.Codes {
			l.Codes[id] = code
		}
	}
	return l
}
func (s *Server) closeParty() {
	p := s.LAN
	if p == nil {
		return
	}
	for _, key := range p.Seats {
		delete(s.sessions, key)
	}
	if p.server != nil {
		go p.server.Close()
	}
	s.LAN = nil
	s.signal("*")
}
func (s *Server) partyCommand(u *Session, c sim.Command) sim.Result {
	if !u.Host || s.worlds[u.World].World.Mode != "network" {
		return sim.No("仅联机世界 Host 可管理连接")
	}
	switch c.Op {
	case "startLAN":
		if s.LAN != nil {
			return sim.No("已有联机会话。请先从原存档结束联机")
		}
		localOnly := c.Mode == "loopback"
		ip := "127.0.0.1"
		if !localOnly {
			ip = ""
			for _, addr := range privateIPs() {
				if c.Name == "" || c.Name == addr {
					ip = addr
					break
				}
			}
			if ip == "" {
				return sim.No("所选私有 IPv4 网卡不可用。连接可信局域网并刷新列表后重试")
			}
		}
		ln, err := net.Listen("tcp4", ip+":0")
		if err != nil {
			return sim.No("局域网监听失败，请检查网卡和防火墙")
		}
		l := &Party{ID: uid(8), World: u.World, LocalOnly: localOnly, Address: "http://" + ln.Addr().String(), Codes: map[string]string{}, Seats: map[string]string{}}
		for id := range s.worlds[u.World].World.Players {
			if id != "p1" {
				l.Codes[id] = strings.ToUpper(uid(6))
			}
		}
		s.LAN = l
		l.server = HTTPServer(s.Handler(false))
		go func() {
			if err := l.server.Serve(ln); err != nil && !errors.Is(err, http.ErrServerClosed) {
				s.mu.Lock()
				if s.LAN == l {
					s.closeParty()
					s.lastError = "联机会话异常结束"
				}
				s.mu.Unlock()
			}
		}()
		s.signal("*")
		if localOnly {
			return sim.Yes("已开启同机双端预检，仅限本机")
		}
		return sim.Yes("已开启可信局域网联机")
	case "renewLAN":
		if s.LAN == nil || s.LAN.World != u.World || c.Target == "p1" || s.worlds[u.World].World.Players[c.Target] == nil {
			return sim.No("席位无效")
		}
		delete(s.sessions, s.LAN.Seats[c.Target])
		delete(s.LAN.Seats, c.Target)
		s.LAN.Codes[c.Target] = strings.ToUpper(uid(6))
		s.signal("*")
		return sim.Yes("旧连接已失效，已生成新邀请码")
	case "endLAN":
		if s.LAN == nil || s.LAN.World != u.World {
			return sim.No("当前世界未开启联机")
		}
		s.closeParty()
		return sim.Yes("联机已结束，世界仍在主机运行")
	}
	return sim.No("未知请求")
}

type JoinRequest struct{ Code, Device string }

func (s *Server) join(req JoinRequest) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	p := s.LAN
	if p == nil {
		return "", errors.New("Host 尚未开启或已结束会话")
	}
	for id, code := range p.Codes {
		if strings.ToUpper(strings.TrimSpace(req.Code)) != code {
			continue
		}
		device := req.Device
		if !safeID.MatchString(device) {
			device = uid(6)
		}
		u := &Session{World: p.World, Viewer: sim.Viewer{Player: id}, SessionID: p.ID, Device: device}
		key := uid(32)
		p.Seats[id] = key
		delete(p.Codes, id)
		s.sessions[key] = u
		s.signal("*")
		return key, nil
	}
	return "", fmt.Errorf("邀请码无效或已使用，请向 Host 核对席位")
}
func HTTPServer(handler http.Handler) *http.Server {
	return &http.Server{Handler: handler, ReadHeaderTimeout: 6 * time.Second, ReadTimeout: 15 * time.Second, WriteTimeout: 55 * time.Second, IdleTimeout: 75 * time.Second, MaxHeaderBytes: 32768}
}

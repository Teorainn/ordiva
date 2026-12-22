package host

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"log"
	maprand "math/rand/v2"
	"regexp"
	"runtime"
	"slices"
	"sort"
	"strings"
	"sync"
	"time"

	"ordiva/internal/sim"
)

type Session struct {
	Host  bool
	World string
	sim.Viewer
	SessionID string
	Device    string
}
type Server struct {
	Stop        func()
	mu          sync.Mutex
	store       *Store
	worlds      map[string]*State
	sessions    map[string]*Session
	active      string
	boot        string
	subscribers map[chan string]struct{}
	LAN         *Party
	lastError   string
	now         func() int64
}

func uid(n int) string {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return hex.EncodeToString(b)
}

// Draw once at creation, outside the deterministic engine. Saving the
// chosen seed makes resets and replays reproduce the same starting map.
func createWorld(spec sim.Spec) (*sim.World, error) {
	if spec.Seed == 0 {
		spec.Seed = 1 + maprand.Int64N(2147483647)
	}
	return sim.New(uid(8), spec)
}

func Start(dir string, now func() int64) (*Server, error) {
	st, err := openStore(dir)
	if err != nil {
		return nil, err
	}
	worlds, err := st.all()
	if err != nil {
		st.close()
		return nil, err
	}
	active, err := st.active()
	if err != nil {
		st.close()
		return nil, err
	}
	if now == nil {
		now = func() int64 { return time.Now().UnixMilli() }
	}
	s := &Server{store: st, worlds: worlds, active: active, boot: uid(24), subscribers: map[chan string]struct{}{}, sessions: map[string]*Session{}, now: now}
	if len(worlds) == 0 {
		w, err := createWorld(sim.Spec{Mode: "tutorial"})
		if err != nil {
			st.close()
			return nil, err
		}
		a := &State{World: w, Clock: sim.Clock{AnchorMS: now(), Speed: 1}}
		if err = st.save(a, nil, true, 0, true); err != nil {
			st.close()
			return nil, err
		}
		s.active = w.ID
		worlds[s.active] = a
	}
	if worlds[s.active] == nil {
		s.active = sim.Keys(worlds)[0]
	}
	s.advanceLocked()
	return s, nil
}
func (s *Server) Close() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.closeParty()
	return s.store.close()
}
func (s *Server) hostSession() string {
	key := uid(32)
	s.sessions[key] = &Session{Host: true, World: s.active, Viewer: sim.Viewer{Player: "p1"}, SessionID: uid(8), Device: "Host"}
	return key
}
func (s *Server) NewHost() string { s.mu.Lock(); defer s.mu.Unlock(); return s.hostSession() }
func (s *Server) Ticker(ctx context.Context) {
	const idle = 180 * time.Millisecond
	timer := time.NewTimer(idle)
	defer timer.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-timer.C:
			s.mu.Lock()
			s.advanceLocked()
			// Yield between durable batches, but don't impose the idle polling
			// interval hundreds of times after a long absence.
			delay := s.nextDelay(idle)
			s.mu.Unlock()
			timer.Reset(delay)
		}
	}
}
func (s *Server) nextDelay(idle time.Duration) time.Duration {
	if s.lastError == "" {
		for _, a := range s.worlds {
			if a.Backlog > 0 {
				return 5 * time.Millisecond
			}
		}
	}
	return idle
}
func (s *Server) signal(world string) {
	for ch := range s.subscribers {
		select {
		case ch <- world:
		default:
			select {
			case <-ch:
			default:
			}
			select {
			case ch <- "*":
			default:
			}
		}
	}
}
func (s *Server) failed(err error) sim.Result {
	log.Print("storage: ", err)
	s.lastError = "存档失败，已保留上一次提交。请检查磁盘。"
	return sim.No(s.lastError)
}
func copyState(st *State) *State {
	a := *st
	// Logged events are immutable. Reuse their values while isolating the
	// slice so speculative changes never mutate an already published state.
	current := *st.World
	current.Events = nil
	a.World = current.Clone()
	a.World.Events = slices.Clone(st.World.Events)
	return &a
}
func (s *Server) advanceLocked() {
	now := s.now()
	for _, id := range sim.Keys(s.worlds) {
		s.syncWorld(id, now)
	}
}

func (s *Server) syncWorld(id string, now int64) error {
	a := s.worlds[id]
	if !a.Running && a.Backlog == 0 {
		return nil
	}
	clock := a.Clock
	due := clock.Due(now, a.World.Config.TickMS) + a.Backlog
	if due < 1 {
		return nil
	}
	b := copyState(a)
	b.Clock = clock
	b.Backlog = max(0, due-128)
	oldTick := b.World.Tick
	b.World.Advance(oldTick+min(due, 128), true)
	if err := s.store.save(b, nil, false, a.World.Seq, b.World.Sandbox() && oldTick/30 != b.World.Tick/30); err != nil {
		s.failed(err)
		return err
	}
	s.lastError = ""
	s.worlds[id] = b
	s.signal(id)
	return nil
}

type Request struct {
	ID, World string
	Cmd       sim.Command
	Spec      sim.Spec
	Viewer    sim.Viewer
	Mark      Mark
}
type Summary struct {
	ID, Name, Mode string
	Running        bool
	Updated        int64
}
type Snapshot struct {
	Game                   sim.View
	Host, Running          bool
	Speed, Backlog         int
	Worlds                 []Summary
	Marks                  []Mark
	Session, Device, Error string
	Lobby                  *Lobby `json:",omitempty"`
}

func (s *Server) snapshot(session *Session, history int) Snapshot {
	a := s.worlds[session.World]
	w := a.World
	v := session.Viewer
	if !session.Host {
		v = sim.Viewer{Player: session.Player}
	}
	out := Snapshot{Game: w.View(v), Running: a.Running, Speed: a.Speed, Backlog: a.Backlog, Host: session.Host, Session: session.SessionID, Device: session.Device}
	if history > 0 && len(out.Game.Events) > history {
		out.Game.Events = out.Game.Events[len(out.Game.Events)-history:]
	}
	if session.Host {
		out.Error = s.lastError
		for _, x := range s.worlds {
			out.Worlds = append(out.Worlds, Summary{ID: x.World.ID, Name: x.World.Name, Mode: x.World.Mode, Updated: x.Updated, Running: x.Running})
		}
		sort.Slice(out.Worlds, func(i, j int) bool { return out.Worlds[i].Updated > out.Worlds[j].Updated })
		if w.Sandbox() && !w.ClockHidden {
			out.Marks, _ = s.store.marks(w.ID)
		}
	}
	if s.LAN != nil && s.LAN.World == session.World {
		out.Lobby = s.lobby(session.Host)
		out.Session = s.LAN.ID
	}
	return out
}
func (s *Server) selectWorld(u *Session, a *State) {
	u.World = a.World.ID
	u.Viewer = sim.Viewer{Player: "p1"}
	s.active = u.World
	s.worlds[u.World] = a
}
func (s *Server) change(u *Session, r Request) sim.Result {
	if !u.Host {
		return sim.No("仅 Host 可管理存档")
	}
	c := r.Cmd
	a := s.worlds[u.World]
	var n *State
	switch c.Op {
	case "open":
		n = s.worlds[c.Target]
		if n == nil {
			return sim.No("没有该存档")
		}
		if err := s.store.save(n, nil, true, n.World.Seq, false); err != nil {
			return s.failed(err)
		}
		s.selectWorld(u, n)
		return sim.Yes("已恢复存档")
	case "create", "reset":
		spec := r.Spec
		if c.Op == "reset" {
			if !a.World.Sandbox() {
				return sim.No("正式世界不能重置")
			}
			spec = a.World.Spec
		}
		w, err := createWorld(spec)
		if err != nil {
			return sim.No(err.Error())
		}
		n = &State{World: w, Clock: sim.Clock{AnchorMS: s.now(), Running: !w.Sandbox(), Speed: 1}}
	case "copy", "restore":
		if !a.World.Sandbox() || a.World.ClockHidden {
			return sim.No("当前世界不允许回放或复制")
		}
		source := a
		if c.Op == "restore" {
			record, err := s.store.at(a.World.ID, r.Mark.Tick, r.Mark.Seq)
			if err != nil {
				return sim.No("复现点不可用")
			}
			source = record
		}
		n = copyState(source)
		n.World.ID = uid(8)
		n.Parent = a.World.ID
		n.Running = false
		n.Backlog = 0
		n.AnchorMS = s.now()
		n.World.Name = source.World.Name + " · 副本"
		n.World.Spec.Name = n.World.Name
	default:
		return sim.No("未知存档操作")
	}
	if err := s.store.save(n, nil, true, 0, true); err != nil {
		return s.failed(err)
	}
	s.selectWorld(u, n)
	return sim.Yes("已进入 " + n.World.Name)
}

var safeID = regexp.MustCompile(`^[A-Za-z0-9_-]{8,80}$`)

func (s *Server) Act(key string, r Request) sim.Result {
	s.mu.Lock()
	defer s.mu.Unlock()
	u := s.sessions[key]
	if u == nil {
		return sim.No("连接已失效")
	}
	if !safeID.MatchString(r.ID) || r.World != u.World {
		return sim.No("会话或请求编号不匹配")
	}
	c := r.Cmd
	if runtime.GOOS == "js" && ((c.Op == "create" && r.Spec.Mode == "network") || c.Op == "startLAN") {
		return sim.No("浏览器独立版仅支持单机和多方推演")
	}
	if strings.TrimSpace(c.Op) == "" {
		return sim.No("动作为空")
	}
	if c.Op == "create" || c.Op == "open" || c.Op == "copy" || c.Op == "reset" || c.Op == "restore" {
		res := s.change(u, r)
		s.signal("*")
		return res
	}
	a := s.worlds[u.World]
	if c.Op == "viewer" {
		if !u.Host || a.World.Players[r.Viewer.Player] == nil {
			return sim.No("未授权的观察者")
		}
		if !a.World.Sandbox() && a.World.Mode != "network" && r.Viewer.Player != "p1" || a.World.Mode == "network" && r.Viewer.Player != "p1" {
			return sim.No("常规世界固定当前身份")
		}
		if !r.Viewer.Debug {
			r.Viewer.Intel = false
			r.Viewer.Vision = false
		}
		if !a.World.Sandbox() && (r.Viewer.Intel || r.Viewer.Vision) {
			return sim.No("只允许在试验存档开启全图或情报")
		}
		u.Viewer = r.Viewer
		return sim.Yes("已更新本连接观察身份")
	}
	if c.Op == "startLAN" || c.Op == "endLAN" || c.Op == "renewLAN" {
		return s.partyCommand(u, c)
	}
	fingerprint, _ := json.Marshal(c)
	digest := fmt.Sprintf("%x", sha256.Sum256(fingerprint))
	prev, err := s.store.receipt(u.World, u.Player, r.ID)
	if err != nil {
		return s.failed(err)
	}
	if prev != nil {
		if prev.Fingerprint != digest {
			return sim.No("同一编号的参数已改变，拒绝执行")
		}
		// A receipt must never revive information hidden since the query.
		if c.Op == "scan" {
			e := a.World.Units[c.Actor]
			if !e.Owns(u.Player) || !e.Active() || !a.World.Sees(e, c.At) || !a.World.Has(e, "scan") || c.Name == "tick" && a.World.ClockHidden || a.World.Restricted[c.Name] {
				return sim.No("该信息已不可读")
			}
		}
		if c.Op == "trial" && !u.Debug {
			return sim.No("需要调试权限")
		}
		result := prev.Result
		if final, ok := a.World.Results[u.Player+"_"+r.ID]; ok {
			result = final
		}
		result.Request = r.ID
		return result
	}
	// Settle elapsed time before accepting a new order. A late submission
	// cannot run retroactively during an overdue tick or offline catch-up.
	now := s.now()
	if s.syncWorld(u.World, now) != nil {
		return sim.No(s.lastError)
	}
	a = s.worlds[u.World]
	if a.Backlog > 0 {
		return sim.No("正在补算，完成后再操作")
	}
	if c.Op == "crossing" && c.Enable && (s.LAN == nil || s.LAN.World != u.World || s.LAN.Seats["p2"] == "") {
		return sim.No("请先开启联机并等待第二席位加入")
	}
	n := copyState(a)
	w := n.World
	c.Request = u.Player + "_" + r.ID
	var result sim.Result
	checkpoint := false
	switch c.Op {
	case "pause", "play", "speed", "step":
		if !u.Host || !w.Sandbox() {
			return sim.No("正式世界的底层时间持续运行")
		}
		if c.Op == "step" {
			if n.Running || c.Amount < 1 || c.Amount > 300 {
				return sim.No("请先暂停，单次可推进 1 至 300 步")
			}
			w.Advance(w.Tick+c.Amount, true)
		} else {
			if c.Op == "speed" && !slices.Contains([]int{1, 2, 4, 8}, c.Amount) {
				return sim.No("不支持的倍率")
			}
			n.Due(now, w.Config.TickMS)
			if c.Op == "speed" {
				n.Speed = c.Amount
			} else {
				n.Running = c.Op == "play"
			}
		}
		result = sim.Yes("运行状态已更新")
	case "save":
		if !u.Host {
			return sim.No("仅 Host 可手动保存")
		}
		checkpoint = w.Sandbox()
		result = sim.Yes("已写入本机存档")
	default:
		result = w.Command(u.Player, c, u.Host && (u.Debug || c.Op == "train" && w.Sandbox()))
		if result.Queued && !n.Running {
			w.Step()
			result = w.Results[c.Request]
		}
		w.Revision++
	}
	result.Request = r.ID
	receipt := Receipt{World: w.ID, Player: u.Player, ID: r.ID, Fingerprint: digest, Tick: w.Tick, Result: result}
	if err = s.store.save(n, &receipt, false, a.World.Seq, checkpoint); err != nil {
		return s.failed(err)
	}
	s.worlds[w.ID] = n
	s.lastError = ""
	s.signal(w.ID)
	return result
}

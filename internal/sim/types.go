// Package sim owns the world. It has no I/O, OS clock, renderer, or model client.
package sim

import (
	"encoding/json"
	"fmt"
	"slices"
	"strings"
)

const (
	Side         = 16
	CoreSide     = Side - 1
	Center       = Side / 2
	RulesVersion = "orbit-2"
	DSLVersion   = "card-1"
	ClockAddress = "engine/time@t4"
	TickCard     = "engine/tick"
	Money        = "credit"
	Node         = "负熵点"
	Rock         = "障碍耐久"
	Signal       = "调度信号"
	Wood         = "木材"
	Stone        = "石材"
	Board        = "木板"
)

type Pos struct{ X, Y int }

func (p Pos) Add(q Pos) Pos { return Pos{p.X + q.X, p.Y + q.Y} }
func abs(a int) int {
	if a < 0 {
		return -a
	}
	return a
}
func (p Pos) Dist(q Pos) int { return abs(p.X-q.X) + abs(p.Y-q.Y) }
func (p Pos) String() string { return fmt.Sprintf("(%d, %d)", p.X, p.Y) }

var Directions = []Pos{{1, 0}, {0, 1}, {-1, 0}, {0, -1}}

type Stock map[string]int

func (s Stock) Clone() Stock {
	n := Stock{}
	for k, v := range s {
		n[k] = v
	}
	return n
}
func (s Stock) Add(k string, n int) { s[k] += n }
func (s Stock) Has(want Stock) bool {
	for k, n := range want {
		if n < 0 || s[k] < n {
			return false
		}
	}
	return true
}
func (s Stock) Sum() int {
	n := 0
	for _, v := range s {
		n += v
	}
	return n
}
func (s Stock) Changed(cost, gain Stock) Stock {
	n := s.Clone()
	for k, v := range cost {
		n[k] -= v
	}
	for k, v := range gain {
		n[k] += v
	}
	return n
}

type Variable struct {
	Name, Scope, Type, Owner, Use     string
	Min, Max, Default, Cents          int
	IncludeMin, IncludeMax, Protected bool
	Version                           int
	Evolution                         *Evolution
}

func (d Variable) Low() int {
	if d.IncludeMin {
		return d.Min
	}
	return d.Min + 1
}
func (d Variable) High() int {
	if d.IncludeMax {
		return d.Max
	}
	return d.Max - 1
}
func (d Variable) Valid(n int) bool { return d.Low() <= n && n <= d.High() }

type Recipe struct {
	Name, Use string
	In, Out   Stock
	Loss      int
}
type Evolution struct {
	Mode                        string
	Period, Delta, Start, Limit int
}
type Config struct {
	Period, Amount, Cap, Fee, Upkeep, MaintainEvery, GrantEvery int
	TokenGrant, ChipGrant, TokenMax, ChipMax, GenFee, LoadFee   int
	TickMS                                                      int
}

func Defaults() Config {
	return Config{Period: 12, Amount: 100, Cap: 1000, Fee: 1, Upkeep: 1, MaintainEvery: 12, GrantEvery: 30, TokenGrant: 8, ChipGrant: 8, TokenMax: 80, ChipMax: 80, GenFee: 3, LoadFee: 2, TickMS: 1000}
}

type Spec struct {
	Name, Mode, Scenario                                                                   string
	Seed                                                                                   int64
	Players, Cap, Initial, SourceInitial, Period, TickMS                                   int
	Fee, Upkeep, MaintainEvery, GrantEvery, TokenGrant, ChipGrant, GenFee, LoadFee, Amount int
	Blank, Extra                                                                           bool
}
type Player struct {
	ID, Name                           string
	Token, Chip, TokenSpent, ChipSpent int
	Generated, Imported, Loaded        int
	Bot                                bool
}
type Cell struct {
	Values     Stock
	Last, Next int
	Issued     int
}
type Room struct {
	ID         int
	Core       string
	Last, Next int
	Sources    []string
	Policy     string
	Targets    []Pos
	Overrides  map[int]string `json:",omitempty"`
}
type Entity struct {
	ID, Name, Kind, Level, Owner, Home     string
	At, Source, Destination                Pos
	Bag                                    Stock
	Cards                                  []string
	HP, MaxHP, Value                       int
	SpawnTick                              int `json:",omitempty"`
	Fixed, Disabled, Returning, Auto, Hold bool
	Block, Intercept, Maintained           bool
	Allowed, Invader, Binding              string
	Order                                  *Command
	Last, Why                              string
	Trips, Kills, Cargo                    int
	LastTick                               int `json:",omitempty"`
}

func (e *Entity) T2() bool            { return e != nil && e.Level == "T2" }
func (e *Entity) Core() bool          { return e != nil && e.Level == "T3" }
func (e *Entity) Active() bool        { return e != nil && !e.Disabled }
func (e *Entity) Owns(id string) bool { return e != nil && e.Owner != "" && e.Owner == id }

type Event struct {
	Seq                                                 int
	Tick                                                int      `json:",omitempty"`
	Witness                                             []string `json:",omitempty"`
	Actor, Owner, Target, Action, Reason, Rule, Request string
	At                                                  Pos
	OK                                                  bool
	Fee, Token, Chip                                    int
	TokenGrant, ChipGrant                               int   `json:",omitempty"`
	Before, After, OtherBefore, OtherAfter              Stock `json:",omitempty"`
}
type Result struct {
	OK                     bool
	Message                string
	ID, Card, Request      string `json:",omitempty"`
	Cached, Queued         bool   `json:",omitempty"`
	Cost, Token, Chip, Seq int    `json:",omitempty"`
}

func Yes(s string) Result { return Result{OK: true, Message: s} }
func No(s string) Result  { return Result{Message: s} }

type Command struct {
	Op, Actor, Target, Kind, Name, Item, Card, Mode, Goal, Fault, Source, Request, Payload string `json:",omitempty"`
	At                                                                                     Pos
	Amount, Threshold, Value                                                               int       `json:",omitempty"`
	Goods                                                                                  Stock     `json:",omitempty"`
	Cards                                                                                  []string  `json:",omitempty"`
	Targets                                                                                []Pos     `json:",omitempty"`
	Variable                                                                               *Variable `json:",omitempty"`
	Recipe                                                                                 *Recipe   `json:",omitempty"`
	Draft                                                                                  *Card     `json:",omitempty"`
	Enable                                                                                 bool      `json:",omitempty"`
}
type Intent struct {
	Player, Rule string
	Cmd          Command
}
type Binding struct {
	ID, Rule string
	At       Pos
}
type World struct {
	ID, Name, Mode, RuleVersion, DSLVersion     string
	Spec                                        Spec
	Config                                      Config
	Width, Height, Tick, Seq, Counter, Revision int
	ClockHidden                                 bool
	Lessons                                     []bool    `json:",omitempty"`
	Crossing                                    *Crossing `json:",omitempty"`
	Rooms                                       []Room
	Players                                     map[string]*Player
	Units                                       map[string]*Entity
	Cells                                       map[int]*Cell
	Defs                                        map[string]Variable
	Globals                                     Stock
	Restricted                                  map[string]bool
	Recipes                                     map[string]Recipe
	Cards                                       map[string]Card
	Cache                                       map[string]string
	Binds                                       map[string]Binding
	Events                                      []Event
	Pending                                     []Intent
	Results                                     map[string]Result
	Stats                                       Stock
}

func (w *World) Sandbox() bool {
	return w.Mode == "tutorial" || w.Mode == "practice" || w.Mode == "lab" || w.Mode == "bots"
}
func (w *World) In(p Pos) bool   { return p.X >= 0 && p.Y >= 0 && p.X < w.Width && p.Y < w.Height }
func (w *World) Index(p Pos) int { return p.X + p.Y*w.Width }
func (w *World) XY(i int) Pos    { return Pos{i % w.Width, i / w.Width} }

// VolumeID indexes storage, terrain and visibility, including the two shared
// axes of a T3V. It does not grant its T3 any authority over those axes.
func (w *World) VolumeID(p Pos) int {
	if !w.In(p) {
		return -1
	}
	return p.X/Side + p.Y/Side*(w.Width/Side)
}

// RoomID is the direct T3 jurisdiction. Local coordinates 1..15 form
// a 15×15 core with centre (8,8). The 31 cells on x=0 or y=0 have only
// T4 authority. Crossing a seam therefore costs exactly one ordinary step.
func (w *World) RoomID(p Pos) int {
	if p.X%Side == 0 || p.Y%Side == 0 {
		return -1
	}
	return w.VolumeID(p)
}
func (w *World) Center() Pos { return Pos{w.Width / 2, w.Height / 2} }
func (w *World) Origin(room int) Pos {
	return Pos{room % (w.Width / Side) * Side, room / (w.Width / Side) * Side}
}
func (w *World) Core(room int) *Entity {
	if room < 0 || room >= len(w.Rooms) {
		return nil
	}
	return w.Units[w.Rooms[room].Core]
}
func (w *World) Occupant(p Pos) *Entity {
	for _, e := range w.Units {
		if e.T2() && e.At == p {
			return e
		}
	}
	return nil
}
func Keys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	return keys
}
func (w *World) Cost() int { return w.Config.Fee }
func (w *World) Clone() *World {
	b, err := json.Marshal(w)
	if err != nil {
		panic(err)
	}
	var n World
	if err = json.Unmarshal(b, &n); err != nil {
		panic(err)
	}
	return &n
}
func (w *World) Log(e Event) Result {
	w.Seq++
	e.Seq = w.Seq
	e.Tick = w.Tick
	if u := w.Units[e.Actor]; u != nil {
		if e.Owner == "" {
			e.Owner = u.Owner
		}
		if e.At == (Pos{}) {
			e.At = u.At
		}
		if e.OK && u.T2() {
			u.Cargo = min(u.Cargo, u.Bag[Money])
		}
		u.Last = e.Action
		u.Why = e.Reason
		u.LastTick = w.Tick
	}
	if publicAction(e.Action) && e.OK {
		for _, id := range Keys(w.Players) {
			if id != e.Owner && w.visibleAt(id, e.At) {
				e.Witness = append(e.Witness, id)
			}
		}
	}
	w.Events = append(w.Events, e)
	if e.OK {
		w.Stats[e.Action]++
		w.recordLesson(e)
		w.Stats["行动费"] += e.Fee
		w.Stats["Token 支出"] += e.Token
		w.Stats["Chip 支出"] += e.Chip
		w.Stats["Token 补给"] += e.TokenGrant
		w.Stats["Chip 补给"] += e.ChipGrant
	} else {
		w.Stats["拒绝"]++
	}
	result := Result{OK: e.OK, Message: e.Reason, Seq: e.Seq, Cost: e.Fee, Token: e.Token, Chip: e.Chip, ID: e.Target, Request: e.Request}
	if e.Request != "" {
		w.Results[e.Request] = result
	}
	return result
}
func (w *World) Reject(i Intent, reason string) Result {
	// Re-evaluate automatic orders, but record an unchanged blocked state
	// once. Every explicit request still gets its own event and receipt.
	if u := w.Units[i.Cmd.Actor]; u != nil && i.Cmd.Request == "" && i.Rule != "" && i.Rule != "manual" && u.Last == Verb(i.Cmd.Op) && u.Why == reason {
		return No(reason)
	}
	return w.Log(Event{Owner: i.Player, Actor: i.Cmd.Actor, Target: i.Cmd.Target, Rule: i.Rule, Action: Verb(i.Cmd.Op), Request: i.Cmd.Request, Reason: reason})
}

var verbs = map[string]string{"move": "移动", "navigate": "寻路", "collect": "采集", "deposit": "交付", "withdraw": "取货", "attack": "攻击", "break": "破障", "invade": "投放", "produce": "生产", "craft": "制造", "load": "装载", "defense": "布防", "supply": "补给", "scan": "获取信息", "regulate": "房间指令", "harvest": "回运", "guard": "护卫", "assign": "指派", "register": "登记", "registerRecipe": "配方", "install": "装载", "generate": "生成", "import": "导入", "publish": "发布", "bind": "绑定", "write": "局部干预"}

func Verb(op string) string {
	if v := verbs[op]; v != "" {
		return v
	}
	return op
}
func cardsLabel(ids []string) string { return strings.Join(ids, " + ") }

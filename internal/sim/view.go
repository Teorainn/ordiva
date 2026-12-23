package sim

import (
	"fmt"
	"slices"
	"strings"
)

// A View is a capability-limited projection. No World object crosses the wire.
type Viewer struct {
	Player               string
	Debug, Vision, Intel bool
}
type RoomView struct {
	Center       Pos
	ID           int
	Mine         bool
	Core, Policy string
	Known, Units int
	Last, Next   *int     `json:",omitempty"`
	Sources      []string `json:",omitempty"`
}
type UnitView struct {
	Entity
	VisibleInfo bool
	Hint        string
	Path        []Pos            `json:",omitempty"`
	Authoring   *CardPermissions `json:",omitempty"`
}
type View struct {
	ID, Name, Mode, RuleVersion, DSLVersion string
	Side, Width, Height                     int
	Min                                     Pos
	Crossing                                *Crossing `json:",omitempty"`
	Tick                                    *int      `json:",omitempty"`
	Clock                                   *Binding  `json:",omitempty"`
	Me                                      Player
	Seats                                   map[string]string
	Config                                  Config
	Cells                                   map[int]Stock
	Units                                   map[string]UnitView
	Rooms                                   []RoomView
	Cards                                   map[string]Card
	Globals                                 Stock
	Defs                                    map[string]Variable
	Recipes                                 map[string]Recipe
	Plans                                   []Blueprint
	Events                                  []Event
	Stats                                   Stock
	Lessons                                 []bool `json:",omitempty"`
	View                                    Viewer
	Spec                                    *Spec `json:",omitempty"`
	Sandbox                                 bool
}

func publicAction(s string) bool {
	return slices.Contains([]string{"移动", "攻击", "破障", "拆除", "失能", "损毁", "投放", "生产", "交付", "发行", "采集", "争格裁定", "拦截"}, s)
}
func (w *World) visibleAt(player string, p Pos) bool {
	for _, e := range w.Units {
		if e.Owns(player) && (e.At == p || w.Sees(e, p)) {
			return true
		}
	}
	return false
}
func (w *World) filterStock(s Stock) Stock {
	if s == nil {
		return nil
	}
	n := Stock{}
	for k, v := range s {
		if !w.Restricted[k] {
			n[k] = v
		}
	}
	return n
}
func (w *World) visibleEvents(v Viewer, visible map[int]bool) []Event {
	events := []Event{}
	for _, e := range w.Events {
		owned := e.Owner == v.Player
		observed := publicAction(e.Action) && e.OK && (slices.Contains(e.Witness, v.Player) || v.Debug && v.Vision) && visible[w.Index(e.At)]
		if !owned && !observed {
			continue
		}
		if w.ClockHidden {
			e.Tick = 0
		}
		e.Witness = nil
		if !owned {
			e.Request = ""
			e.Token, e.Chip, e.TokenGrant, e.ChipGrant = 0, 0, 0, 0
			e.Fee = 0
			e.OtherBefore = nil
			e.OtherAfter = nil
			e.Before = nil
			e.After = nil
			e.Rule = ""
			e.Reason = fmt.Sprintf("%s · %s", e.At, e.Action)
		} else {
			if u := w.Units[e.Target]; e.Target != "" && !u.Owns(v.Player) && !v.Intel && e.Action != "攻击" && e.Action != "投放" && e.Action != "生产" {
				e.OtherBefore = nil
				e.OtherAfter = nil
			}
			e.Before = w.filterStock(e.Before)
			e.After = w.filterStock(e.After)
			e.OtherBefore = w.filterStock(e.OtherBefore)
			e.OtherAfter = w.filterStock(e.OtherAfter)
		}
		hide := false
		for k, off := range w.Restricted {
			if off && (strings.Contains(e.Reason, k) || strings.Contains(e.Rule, k)) {
				hide = true
			}
		}
		if !hide {
			events = append(events, e)
		}
	}
	return events
}
func (w *World) View(v Viewer) View {
	if !v.Debug {
		v.Vision = false
		v.Intel = false
	}
	me := w.Players[v.Player]
	if me == nil {
		return View{}
	}
	out := View{ID: w.ID, Name: w.Name, Mode: w.Mode, RuleVersion: w.RuleVersion, DSLVersion: w.DSLVersion, Side: Side, Min: w.Min(), Width: w.Width, Height: w.Height, Me: *me, View: v, Config: w.Config, Seats: map[string]string{}, Cells: map[int]Stock{}, Units: map[string]UnitView{}, Cards: map[string]Card{}, Globals: Stock{}, Defs: map[string]Variable{}, Recipes: map[string]Recipe{}, Plans: Blueprints(), Stats: Stock{}, Lessons: slices.Clone(w.lessonProgress()), Sandbox: w.Sandbox()}
	if v.Debug {
		s := w.Spec
		out.Spec = &s
		if v.Intel {
			out.Stats = w.Stats.Clone()
		}
	}
	if !w.ClockHidden {
		t := w.Tick
		out.Tick = &t
		ref := w.Binds[ClockAddress]
		out.Clock = &ref
	}
	for id, p := range w.Players {
		out.Seats[id] = p.Name
	}
	for k, d := range w.Defs {
		if !w.Restricted[k] {
			if w.ClockHidden {
				d.Evolution = nil
			}
			out.Defs[k] = d
			if d.Scope == "global" {
				out.Globals[k], _ = w.Read(k, w.Globals, w.Tick)
			}
		}
	}
	for j, plan := range out.Plans {
		if w.restrictedStock(plan.BOM) {
			out.Plans[j].BOM = nil
		}
	}
	for k, r := range w.Recipes {
		ok := true
		for key, off := range w.Restricted {
			if off && (r.In[key] != 0 || r.Out[key] != 0) {
				ok = false
			}
		}
		if ok {
			out.Recipes[k] = r
		}
	}
	for id, c := range w.Cards {
		if c.Owner != "" && c.Owner != v.Player || c.Do == "clock" && w.ClockHidden {
			continue
		}
		if c.Scope == "T4" || c.Scope == "T1" {
			if !v.Debug || !v.Intel {
				continue
			}
		}
		out.Cards[id] = c
	}
	for _, r := range w.Rooms {
		h := w.Units[r.Core]
		rv := RoomView{ID: r.ID, Center: w.RoomCenter(r.ID), Mine: h.Owns(v.Player)}
		if rv.Mine {
			rv.Core = h.ID
			rv.Policy = r.Policy
		}
		if v.Debug && v.Intel {
			if !w.ClockHidden {
				a, b := r.Last, r.Next
				rv.Last = &a
				rv.Next = &b
			}
			if v.Vision {
				rv.Sources = slices.Clone(r.Sources)
			}
		}
		out.Rooms = append(out.Rooms, rv)
	}
	visible := w.Vision(v.Player)
	if v.Vision {
		for k := 0; k < w.Width*w.Height; k++ {
			visible[k] = true
		}
	}
	for index := range visible {
		p := w.XY(index)
		s := w.predicted(p, w.Tick)
		for k, d := range w.Defs {
			if d.Scope == "cell" && (d.Evolution != nil || d.Default != 0) {
				s[k], _ = w.Read(k, s, w.Tick)
			}
		}
		out.Cells[index] = w.filterStock(s)
		out.Rooms[w.RoomID(p)].Known++
	}
	for id, e := range w.Units {
		own := e.Owns(v.Player)
		if !own && !visible[w.Index(e.At)] {
			continue
		}
		u := UnitView{Entity: *e, VisibleInfo: own || v.Intel}
		if own {
			u.Authoring = w.cardPermissions(e)
		}
		if u.VisibleInfo {
			u.Hint = w.Hint(e)
			u.Bag = w.filterStock(e.Bag)
			for k, d := range w.Defs {
				if d.Scope == "entity" && !w.Restricted[k] && k != "核心稳定度" {
					u.Bag[k], _ = w.Read(k, e.Bag, w.Tick)
				}
			}
			if own && e.T2() && !e.Fixed {
				dest, radius := e.Source, 0
				if e.Returning || e.Cargo > 0 && e.At == e.Source && w.Has(e, "haul") {
					if h := w.Units[e.Home]; h != nil {
						dest = h.At
						radius = 1
					}
				}
				if e.Order != nil {
					dest = e.Order.At
					radius = 0
					switch e.Order.Op {
					case "break":
						radius = 1
					case "attack":
						radius = min(reach(e), w.Range(e))
					}
				}
				if !e.Hold && (e.Order != nil || w.Has(e, "gather")) {
					for _, p := range w.plannedRoute(e, e.At, dest, radius) {
						if !visible[w.Index(p)] {
							break
						}
						u.Path = append(u.Path, p)
					}
				}
			}
		} else {
			u.Entity = Entity{ID: e.ID, Kind: e.Kind, Owner: e.Owner, Name: e.Name, Level: e.Level, At: e.At, HP: e.HP, MaxHP: e.MaxHP, Fixed: e.Fixed, Disabled: e.Disabled}
		}
		if w.ClockHidden {
			u.LastTick = 0
			u.SpawnTick = 0
		}
		if w.Restricted != nil {
			for k, off := range w.Restricted {
				if off && strings.Contains(u.Why, k) {
					u.Why = ""
				}
			}
		}
		out.Units[id] = u
		out.Rooms[w.RoomID(e.At)].Units++
	}
	if d := w.Crossing; d != nil && d.Units[v.Player] != "" {
		out.Crossing = d
	}
	out.Events = w.visibleEvents(v, visible)
	return out
}

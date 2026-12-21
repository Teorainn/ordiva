// Browser storage keeps each accepted command, audit batch and snapshot in
// one IndexedDB transaction. Never publish a speculative state on quota failure.
package host

import (
	"encoding/json"
	"errors"
	"strings"
	"syscall/js"
)

type Store struct{}

func browserStore(op string, args any, dest any) error {
	raw, err := json.Marshal(args)
	if err != nil {
		return err
	}
	result := make(chan js.Value, 1)
	done := js.FuncOf(func(_ js.Value, args []js.Value) any { result <- args[0]; return nil })
	defer done.Release()
	js.Global().Call("ordivaDB", op, string(raw), done)
	value := <-result
	if value.IsNull() {
		return errors.New("无法访问浏览器存档")
	}
	if dest == nil {
		return nil
	}
	return json.Unmarshal([]byte(value.String()), dest)
}

func openStore(_ string) (*Store, error) { return &Store{}, nil }
func (s *Store) close() error            { return nil }

func (s *Store) all() (map[string]*State, error) {
	var worlds map[string]*State
	if err := browserStore("all", nil, &worlds); err != nil {
		return nil, err
	}
	for id, a := range worlds {
		if a == nil || a.World == nil || a.World.ID != id || a.World.Validate() != nil {
			return nil, errors.New("浏览器存档不完整，已保留原件")
		}
	}
	return worlds, nil
}

func (s *Store) active() (string, error) {
	var id string
	err := browserStore("active", nil, &id)
	return id, err
}

func (s *Store) receipt(world, player, key string) (*Receipt, error) {
	var receipt *Receipt
	err := browserStore("receipt", []string{world, player, key}, &receipt)
	return receipt, err
}

func (s *Store) marks(id string) ([]Mark, error) {
	var marks []Mark
	err := browserStore("marks", id, &marks)
	return marks, err
}

func (s *Store) at(id string, tick, seq int) (*State, error) {
	var a State
	if err := browserStore("at", []any{id, tick, seq}, &a); err != nil {
		return nil, err
	}
	if a.World == nil || a.World.ID != id {
		return nil, errors.New("复现点不可用")
	}
	return &a, a.World.Validate()
}

func (s *Store) save(a *State, r *Receipt, active bool, last int, checkpoint bool) error {
	w := a.World
	snapshot := a.snapshot()
	rows := []*Receipt{}
	if r != nil {
		rows = append(rows, r)
	}
	for key, final := range w.Results {
		player, id, ok := strings.Cut(key, "_")
		if !ok || r != nil && player == r.Player && id == r.ID {
			continue
		}
		prev, err := s.receipt(w.ID, player, id)
		if err != nil {
			return err
		}
		if prev == nil || !prev.Result.Queued {
			continue
		}
		final.Request = id
		prev.Tick, prev.Result = w.Tick, final
		rows = append(rows, prev)
	}
	start := 0
	for start < len(w.Events) && w.Events[start].Seq <= last {
		start++
	}
	err := browserStore("save", map[string]any{"state": snapshot, "rows": rows, "active": active,
		"checkpoint": checkpoint, "events": w.Events[start:]}, nil)
	if err == nil {
		a.committed(snapshot)
	}
	return err
}

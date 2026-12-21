package host

import (
	"slices"
	"time"

	"ordiva/internal/sim"
)

type State struct {
	World *sim.World
	sim.Clock
	Backlog int
	Parent  string
	Updated int64
}
type Receipt struct {
	World, Player, ID, Fingerprint string
	Tick                           int
	Result                         sim.Result
}

type Mark struct{ Tick, Seq int }

func (a *State) snapshot() State {
	// Keep a bounded display window in memory. Audit every event from this
	// batch before discarding its prefix, including large offline advances.
	w := a.World
	snapshot := *a
	snapshot.Updated = time.Now().UnixMilli()
	compact := *w
	if len(w.Events) > 512 {
		compact.Events = slices.Clone(w.Events[len(w.Events)-512:])
	}
	// Final responses belong to their durable, indexed receipt. Carrying all
	// past requests in the hot world would grow every tick and checkpoint.
	compact.Results = map[string]sim.Result{}
	snapshot.World = &compact
	return snapshot
}

func (a *State) committed(snapshot State) {
	w := a.World
	a.Updated = snapshot.Updated
	w.Events = snapshot.World.Events
	w.Results = snapshot.World.Results
}

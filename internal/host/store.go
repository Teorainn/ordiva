package host

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	_ "modernc.org/sqlite"
	"ordiva/internal/sim"
)

type State struct {
	World *sim.World
	sim.Clock
	Backlog int
	Parent  string
	Updated int64
}
type Store struct{ db *sql.DB }
type Receipt struct {
	World, Player, ID, Fingerprint string
	Tick                           int
	Result                         sim.Result
}

func openStore(dir string) (*Store, error) {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, err
	}
	db, err := sql.Open("sqlite", filepath.Join(dir, "islands.sqlite"))
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	_, err = db.Exec(`
 PRAGMA busy_timeout=5000;
 PRAGMA foreign_keys=ON;
 PRAGMA journal_mode=WAL;
 PRAGMA synchronous=FULL;
 CREATE TABLE IF NOT EXISTS worlds(id TEXT PRIMARY KEY, updated INTEGER NOT NULL, state BLOB NOT NULL);
 CREATE TABLE IF NOT EXISTS receipts(world TEXT, player TEXT, id TEXT, body BLOB, PRIMARY KEY(world,player,id));
 CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value TEXT);
 CREATE TABLE IF NOT EXISTS audit(world TEXT,seq INTEGER,body BLOB,PRIMARY KEY(world,seq));
 CREATE TABLE IF NOT EXISTS milestones(world TEXT,tick INTEGER,seq INTEGER,body BLOB,PRIMARY KEY(world,tick,seq));
 `)
	if err != nil {
		db.Close()
		return nil, err
	}
	return &Store{db: db}, nil
}
func (s *Store) all() (map[string]*State, error) {
	rows, err := s.db.Query("SELECT id,state FROM worlds ORDER BY updated DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	states := map[string]*State{}
	for rows.Next() {
		var id string
		var b []byte
		if err := rows.Scan(&id, &b); err != nil {
			return nil, err
		}
		var a State
		if err := json.Unmarshal(b, &a); err != nil || a.World == nil || a.World.ID != id {
			return nil, fmt.Errorf("存档 %s 损坏，已保留原件", id)
		}
		if err := a.World.Validate(); err != nil {
			return nil, fmt.Errorf("%s 加载校验失败 · %w", id, err)
		}
		states[id] = &a
	}
	return states, rows.Err()
}
func (s *Store) active() (string, error) {
	var id string
	err := s.db.QueryRow("SELECT value FROM preferences WHERE key='active'").Scan(&id)
	if errors.Is(err, sql.ErrNoRows) {
		err = nil
	}
	return id, err
}
func (s *Store) receipt(world, player, key string) (*Receipt, error) {
	var b []byte
	var r Receipt
	err := s.db.QueryRow("SELECT body FROM receipts WHERE world=? AND player=? AND id=?", world, player, key).Scan(&b)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return &r, json.Unmarshal(b, &r)
}

// The command response and world share one SQLite transaction. Clients only
// receive a success after COMMIT. A cancelled HTTP response cannot undo it.
func (s *Store) save(a *State, r *Receipt, active bool, last int, checkpoint bool) error {
	w := a.World
	// Keep a bounded display window in memory. Audit every event from this
	// batch before discarding its prefix, including large offline advances.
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
	b, err := json.Marshal(snapshot)
	if err != nil {
		return err
	}
	tx, err := s.db.Begin()
	if err != nil {
		return err
	}
	defer tx.Rollback()
	_, err = tx.Exec("INSERT INTO worlds VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,state=excluded.state", w.ID, snapshot.Updated, b)
	if err != nil {
		return err
	}
	if active {
		if _, err = tx.Exec("INSERT OR REPLACE INTO preferences VALUES('active',?)", w.ID); err != nil {
			return err
		}
	}
	if r != nil {
		raw, err := json.Marshal(r)
		if err != nil {
			return err
		}
		if _, err = tx.Exec("INSERT INTO receipts VALUES(?,?,?,?)", r.World, r.Player, r.ID, raw); err != nil {
			return err
		}
	}
	for key, final := range w.Results {
		player, id, ok := strings.Cut(key, "_")
		if !ok || r != nil && player == r.Player && id == r.ID {
			continue
		}
		var raw []byte
		err := tx.QueryRow("SELECT body FROM receipts WHERE world=? AND player=? AND id=?", w.ID, player, id).Scan(&raw)
		if errors.Is(err, sql.ErrNoRows) {
			// Isolated copies inherit intent state without sharing the parent ledger.
			continue
		}
		if err != nil {
			return err
		}
		var queued Receipt
		if err = json.Unmarshal(raw, &queued); err != nil {
			return err
		}
		if !queued.Result.Queued {
			continue
		}
		final.Request = id
		queued.Result = final
		queued.Tick = w.Tick
		raw, err = json.Marshal(queued)
		if err != nil {
			return err
		}
		if _, err = tx.Exec("UPDATE receipts SET body=? WHERE world=? AND player=? AND id=?", raw, w.ID, player, id); err != nil {
			return err
		}
	}
	for _, e := range w.Events {
		if e.Seq <= last {
			continue
		}
		raw, err := json.Marshal(e)
		if err != nil {
			return err
		}
		if _, err = tx.Exec("INSERT INTO audit VALUES(?,?,?)", w.ID, e.Seq, raw); err != nil {
			return err
		}
	}
	if checkpoint {
		if _, err = tx.Exec("INSERT OR REPLACE INTO milestones VALUES(?,?,?,?)", w.ID, w.Tick, w.Seq, b); err != nil {
			return err
		}
		if _, err = tx.Exec("DELETE FROM milestones WHERE world=? AND rowid NOT IN (SELECT rowid FROM milestones WHERE world=? ORDER BY tick DESC,seq DESC LIMIT 24)", w.ID, w.ID); err != nil {
			return err
		}
	}
	if err = tx.Commit(); err != nil {
		return err
	}
	a.Updated = snapshot.Updated
	w.Events = compact.Events
	w.Results = compact.Results
	return nil
}

type Mark struct{ Tick, Seq int }

func (s *Store) marks(id string) ([]Mark, error) {
	rows, err := s.db.Query("SELECT tick,seq FROM milestones WHERE world=? ORDER BY tick DESC,seq DESC LIMIT 24", id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Mark{}
	for rows.Next() {
		var m Mark
		if err := rows.Scan(&m.Tick, &m.Seq); err != nil {
			return nil, err
		}
		out = append(out, m)
	}
	return out, rows.Err()
}
func (s *Store) at(id string, tick, seq int) (*State, error) {
	var b []byte
	if err := s.db.QueryRow("SELECT body FROM milestones WHERE world=? AND tick=? AND seq=?", id, tick, seq).Scan(&b); err != nil {
		return nil, err
	}
	var a State
	if err := json.Unmarshal(b, &a); err != nil {
		return nil, err
	}
	return &a, a.World.Validate()
}
func (s *Store) close() error { return s.db.Close() }

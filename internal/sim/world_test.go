package sim

import (
	"encoding/json"
	"reflect"
	"testing"
)

func fixture(t *testing.T, mode string) *World {
	t.Helper()
	w, e := New("test", Spec{Mode: mode, Seed: 731})
	if e != nil {
		t.Fatal(e)
	}
	return w
}
func TestIncome(t *testing.T) {
	w := fixture(t, "tutorial")
	u, h := w.Units["u1"], w.Core(0)
	if len(w.Rooms) != 1 || h.Bag[Money] != 31 || w.Players["p1"].Quota != 6 || u.Bag[Money] != 8 {
		t.Fatal(h, u, w.Players["p1"])
	}
	for j := 0; j < 6; j++ {
		w.Step()
		t.Log(w.Tick, u.At, u.Bag[Money], h.Bag[Money], u.Cargo, u.Last, u.Why)
	}
	if h.Bag[Money] != 81 || u.Bag[Money] != 2 || u.Trips != 1 {
		t.Fatal("账本不符")
	}
	w.Advance(14, true)
	if u.Trips < 2 {
		t.Fatal("无法自动补给并再次交付", u, w.Events)
	}
}
func TestReplay(t *testing.T) {
	for _, mode := range []string{"tutorial", "practice", "live", "bots", "lab", "network"} {
		t.Run(mode, func(t *testing.T) {
			w := fixture(t, mode)
			w.Advance(35, false)
			copy := w.Clone()
			w.Advance(120, false)
			copy.Advance(120, true)
			if err := copy.Validate(); err != nil {
				t.Fatal(err)
			}
			a, _ := json.Marshal(w)
			b, _ := json.Marshal(copy)
			if !reflect.DeepEqual(a, b) {
				t.Fatalf("进度发生偏差 %d, %d", len(a), len(b))
			}
			t.Log(w.Stats)
			if mode == "bots" && w.Stats["攻击"] == 0 {
				t.Fatal("没有接敌")
			}
		})
	}
}
func TestRoomAndGeneration(t *testing.T) {
	for seed := int64(1); seed < 101; seed++ {
		w, err := New("test", Spec{Mode: "tutorial", Seed: seed})
		if err != nil {
			t.Fatal(err)
		}
		w.Advance(14, true)
		if w.Units["u1"].Trips < 2 {
			t.Fatal(seed, w.Events)
		}
	}
}
func TestClock(t *testing.T) {
	a := Clock{Running: true, AnchorMS: 20000, Speed: 1}
	if a.Due(25800, 1000) != 5 || a.Due(25800, 1000) != 0 || a.Due(26000, 1000) != 1 {
		t.Fatal("lost subsecond")
	}
}

func TestVerificationCenter(t *testing.T) {
	all := Checks("")
	if len(all) != 60 {
		t.Fatalf("缺少验收条目，只有 %d 条", len(all))
	}
	external := map[string]string{"R25": "未执行", "R36": "未执行", "R42": "未执行", "R48": "受阻", "R49": "受阻", "R50": "受阻", "R51": "未执行"}
	for _, c := range all {
		status := external[c.ID]
		if status == "" {
			status = "通过"
		}
		if c.Status != status {
			t.Errorf("%s %s · %s | %v", c.ID, c.Title, c.Detail, c.Trace)
		}
	}
}

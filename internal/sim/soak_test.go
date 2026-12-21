package sim

import (
	"reflect"
	"testing"
	"time"
)

// Advance a whole default day in virtual time. Compare the complete journal,
// balances, wake sources, activation times, clock, identities and geometry.
func TestOneDayAndSegmentedResume(t *testing.T) {
	if testing.Short() {
		t.Skip("simulated day")
	}
	a := fixture(t, "live")
	b := a.Clone()
	start := time.Now()
	steps := a.Advance(86400, false)
	elapsed := time.Since(start)
	start = time.Now()
	events := 0
	for _, at := range []int{37, 9001, 9001, 86390, 86400} {
		events += b.Advance(at, true)
		if at == 9001 {
			b = b.Clone()
		}
	}
	fast := time.Since(start)
	t.Logf("seed=%d ticks=%d transitions=%d actual_events=%d full=%s segmented=%s", a.Spec.Seed, steps, events, len(a.Events), elapsed, fast)
	if events >= steps/2 || !reflect.DeepEqual(a, b) || a.Validate() != nil || b.Validate() != nil {
		t.Fatal("one-day state mismatch")
	}
}

func TestExtendedCourierReplay(t *testing.T) {
	for _, mode := range []string{"tutorial", "bots"} {
		a := fixture(t, mode)
		b := a.Clone()
		a.Advance(1200, false)
		for at := 73; at < 1200; at += 73 {
			b.Advance(at, true)
			if at%219 == 0 {
				b = b.Clone()
			}
		}
		b.Advance(1200, true)
		if err := b.Validate(); err != nil {
			t.Fatal(mode, err)
		}
		if !reflect.DeepEqual(a, b) {
			t.Fatal(mode, "segmented replay diverged")
		}
		t.Logf("%s trips=%d attacks=%d events=%d activities=%d", mode, b.Stats["交付"], b.Stats["攻击"], b.Seq, b.Stats["行动费"])
	}
}

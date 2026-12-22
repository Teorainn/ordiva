package sim

import "slices"

// Keep evidence of achieved goals even after the event window has rolled over.
// Navigation, including skipping a lesson, never changes a simulation goal.
func (w *World) recordLesson(e Event) {
	if w.Mode != "tutorial" && w.Mode != "practice" || e.Owner != "p1" {
		return
	}
	if len(w.Lessons) != 9 {
		w.Lessons = make([]bool, 9)
	}
	switch e.Action {
	case "交付":
		if w.Units[e.Target].Core() && e.OtherAfter[Money] > e.OtherBefore[Money] {
			w.Stats["教程交付"]++
			w.Lessons[0] = true
			w.Lessons[8] = w.Mode == "practice" && w.Stats["教程交付"] >= 2
		}
	case "生产", "装载":
		u := w.Units[e.Actor]
		if e.Action == "生产" {
			u = w.Units[e.Target]
			if !u.T2() {
				return
			}
			b, _ := Plan(u.Kind)
			switch {
			case u.Fixed:
				w.Lessons[5] = true
			case slices.Equal(u.Cards, b.Cards):
				// The initial demonstration unit was built by the world.
				if w.Mode == "practice" || w.Stats["生产"] > 1 {
					w.Lessons[1] = true
				}
			default:
				w.Lessons[2] = true
			}
		}
		if u.T2() {
			for _, id := range u.Cards {
				c := w.Cards[id]
				if c.Owner == e.Owner && c.Family == "return" {
					w.Lessons[3] = true
				}
			}
		}
	case "破障":
		if e.OtherBefore[Rock] > 0 && e.OtherAfter[Rock] == 0 {
			w.Lessons[4] = true
		}
	case "制造":
		if e.Rule == Board {
			w.Lessons[6] = true
		}
	case "布防":
		if e.Rule == "allow" {
			w.Lessons[7] = true
		}
	}
}

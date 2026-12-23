package sim

import "slices"

// Order matches the player guide. Keep the saved goals when the guide changes.
const (
	lessonDelivery = iota
	lessonPreset
	lessonCustom
	lessonCard
	lessonRock
	lessonCraft
	lessonBuild
	lessonResource
	lessonAccess
	lessonPractice
	lessonCount
)

func (w *World) lessonProgress() []bool {
	if w.Mode != "tutorial" && w.Mode != "practice" {
		return nil
	}
	if len(w.Lessons) == lessonCount {
		return w.Lessons
	}
	flags := make([]bool, lessonCount)
	if old := w.Lessons; len(old) == 9 {
		// v0.1.0 taught construction before crafting, with no registration goal.
		copy(flags[:lessonCraft], old[:5])
		flags[lessonCraft], flags[lessonBuild] = old[6], old[5]
		flags[lessonAccess], flags[lessonPractice] = old[7], old[8]
	}
	return flags
}

// Keep evidence of achieved goals even after the event window has rolled over.
// Navigation, including skipping a lesson, never changes a simulation goal.
func (w *World) recordLesson(e Event) {
	if w.Mode != "tutorial" && w.Mode != "practice" || e.Owner != "p1" {
		return
	}
	w.Lessons = w.lessonProgress()
	switch e.Action {
	case "交付":
		if w.Units[e.Target].Core() && e.OtherAfter[Money] > e.OtherBefore[Money] {
			w.Stats["教程交付"]++
			w.Lessons[lessonDelivery] = true
			w.Lessons[lessonPractice] = w.Mode == "practice" && w.Stats["教程交付"] >= 2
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
				w.Lessons[lessonBuild] = true
			case slices.Equal(u.Cards, b.Cards):
				// The initial demonstration unit was built by the world.
				if w.Mode == "practice" || w.Stats["生产"] > 1 {
					w.Lessons[lessonPreset] = true
				}
			default:
				w.Lessons[lessonCustom] = true
			}
		}
		if u.T2() {
			for _, id := range u.Cards {
				c := w.Cards[id]
				if c.Owner == e.Owner && c.Family == "return" {
					w.Lessons[lessonCard] = true
				}
			}
		}
	case "破障":
		if e.OtherBefore[Rock] > 0 && e.OtherAfter[Rock] == 0 {
			w.Lessons[lessonRock] = true
		}
	case "制造":
		if e.Rule == Board && e.After[Board] > e.Before[Board] {
			w.Lessons[lessonCraft] = true
		}
	case "注册资源":
		w.Lessons[lessonResource] = true
	case "布防":
		if e.Rule == "allow" {
			w.Lessons[lessonAccess] = true
		}
	}
}

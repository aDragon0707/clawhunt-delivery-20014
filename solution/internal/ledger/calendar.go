package ledger

import "time"

func (s *Store) Query(order, zone, day string) (View, int) {
	if zone == "" || zone == "Local" {
		return View{}, 400
	}
	loc, err := time.LoadLocation(zone)
	if err != nil {
		return View{}, 400
	}
	if _, err := time.Parse(time.DateOnly, day); day != "" && err != nil {
		return View{}, 400
	}
	v, status := s.Read(order)
	selected := []Event{}
	v.Issues = map[string]int{}
	for _, e := range v.Events {
		t, err := time.Parse(time.RFC3339, e.At)
		if err != nil {
			return View{}, 500
		}
		e.Day = t.In(loc).Format(time.DateOnly)
		if day == "" || e.Day == day {
			selected = append(selected, e)
			if e.Damaged > 0 {
				v.Issues[e.ID] = e.Damaged
			}
		}
	}
	v.Events = selected
	return v, status
}

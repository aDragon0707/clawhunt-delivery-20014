package ledger

import "time"

// Build calendar buckets in arrival order and keep the order-wide totals.
func (s *Store) Query(order, zone, day string) (View, int) {
	loc, err := time.LoadLocation(zone)
	if err != nil || zone == "" || zone == "Local" {
		return View{}, 400
	}
	if _, err := time.Parse(time.DateOnly, day); day != "" && err != nil {
		return View{}, 400
	}
	v, status := s.Read(order)
	if status != 200 {
		return v, status
	}
	buckets := map[string][]Event{}
	for i, item := range v.Events {
		t, err := time.Parse(time.RFC3339, item.At)
		if err != nil {
			return View{}, 500
		}
		item.Day = t.In(loc).Format(time.DateOnly)
		v.Events[i] = item
		buckets[item.Day] = append(buckets[item.Day], item)
	}
	if day != "" {
		v.Events = append([]Event{}, buckets[day]...)
		v.Issues = map[string]int{}
		for _, item := range v.Events {
			if item.Damaged != 0 {
				v.Issues[item.ID] = item.Damaged
			}
		}
	}
	return v, 200
}

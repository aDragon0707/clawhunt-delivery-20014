package ledger

import (
	"encoding/json"
	"errors"
	"time"
)

// Version two stores instants, not a warehouse calendar. The offset lets
// old terminals see the original wall clock after a downgrade.
type instant struct {
	Order   string `json:"order"`
	ID      string `json:"id"`
	Unix    int64  `json:"unix"`
	Offset  int    `json:"offset"`
	Units   int    `json:"units"`
	Damaged int    `json:"damaged"`
	Ack     bool   `json:"ack"`
}
type timeline struct {
	Version  int            `json:"version"`
	Orders   map[string]int `json:"orders"`
	Timeline []instant      `json:"timeline"`
}

func encode(d Record) ([]byte, error) {
	if d.Version == 1 {
		return json.Marshal(d)
	}
	out := timeline{2, d.Orders, []instant{}}
	for _, e := range d.Events {
		t, err := time.Parse(time.RFC3339, e.At)
		if err != nil {
			return nil, err
		}
		_, offset := t.Zone()
		out.Timeline = append(out.Timeline, instant{e.Order, e.ID, t.Unix(), offset, e.Units, e.Damaged, e.Ack})
	}
	return json.Marshal(out)
}

func restore(raw []byte, d *Record) error {
	var src timeline
	if err := json.Unmarshal(raw, &src); err != nil {
		return err
	}
	if src.Timeline == nil || d.Events != nil {
		return errors.New("missing timeline")
	}
	d.Events = []Event{}
	for _, row := range src.Timeline {
		if row.Offset%60 != 0 || row.Offset <= -86400 || row.Offset >= 86400 {
			return errors.New("bad offset")
		}
		t := time.Unix(row.Unix, 0).In(time.FixedZone("", row.Offset))
		in := Input{row.Order, row.ID, t.Format(time.RFC3339), row.Units, row.Damaged}
		d.Events = append(d.Events, Event{Input: in, Ack: row.Ack})
	}
	return nil
}

func (s *Store) Version() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.state.Version
}
func (s *Store) Migrate(version int) int {
	if version != 1 && version != 2 {
		return 400
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if version == s.state.Version {
		return 200
	}
	next := s.state
	next.Version = version
	if s.save(next) != nil {
		return 500
	}
	return 200
}

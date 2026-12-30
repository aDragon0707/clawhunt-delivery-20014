package ledger

import (
	"bytes"
	"encoding/json"
	"errors"
	"time"
)

// Encode rows directly into the transfer stream, without an intermediate timeline.
func encode(d Record) ([]byte, error) {
	if d.Version == 1 {
		return json.Marshal(d)
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	buf.WriteString(`{"version":2,"orders":`)
	if err := enc.Encode(d.Orders); err != nil {
		return nil, err
	}
	buf.WriteString(`,"timeline":[`)
	for i, e := range d.Events {
		if i > 0 {
			buf.WriteByte(',')
		}
		at, err := time.Parse(time.RFC3339, e.At)
		if err != nil {
			return nil, err
		}
		_, diff := at.Zone()
		if err = enc.Encode(map[string]any{"id": e.ID, "order": e.Order, "units": e.Units, "damaged": e.Damaged, "ack": e.Ack, "unix": at.Unix(), "offset": diff}); err != nil {
			return nil, err
		}
	}
	buf.WriteString("]}")
	return buf.Bytes(), nil
}

func restore(raw []byte, d *Record) error {
	var source struct {
		Timeline []struct {
			Input
			Unix   int64
			Offset int
			Ack    bool
		}
	}
	if err := json.Unmarshal(raw, &source); err != nil {
		return err
	}
	if source.Timeline == nil || d.Events != nil {
		return errors.New("invalid timeline")
	}
	d.Events = make([]Event, len(source.Timeline))
	for i, row := range source.Timeline {
		if row.Offset%60 != 0 || row.Offset <= -86400 || row.Offset >= 86400 {
			return errors.New("invalid offset")
		}
		at := time.Unix(row.Unix, 0).In(time.FixedZone("", row.Offset))
		row.At = at.Format(time.RFC3339)
		d.Events[i] = Event{Input: row.Input, Ack: row.Ack}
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

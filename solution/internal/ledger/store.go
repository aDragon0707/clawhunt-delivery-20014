package ledger

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"sync"
	"time"
)

type Input struct {
	Order   string `json:"order"`
	ID      string `json:"id"`
	At      string `json:"at"`
	Units   int    `json:"units"`
	Damaged int    `json:"damaged"`
}
type Event struct {
	Input
	Day string `json:"day"`
	Ack bool   `json:"ack"`
}
type Record struct {
	Version int            `json:"version"`
	Orders  map[string]int `json:"orders"`
	Events  []Event        `json:"events"`
}
type View struct {
	Ordered  int            `json:"ordered"`
	Received int            `json:"received"`
	Open     int            `json:"open"`
	Events   []Event        `json:"events"`
	Issues   map[string]int `json:"issues"`
}
type Store struct {
	mu    sync.RWMutex
	path  string
	state Record
}

var china, _ = time.LoadLocation("Asia/Shanghai")
var ident = regexp.MustCompile("^[A-Za-z0-9_-]{1,48}$")

func Open(path string) (*Store, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	s := &Store{path: path}
	if err = checkTransfer(raw); err != nil {
		return nil, err
	}
	if err = json.Unmarshal(raw, &s.state); err != nil {
		return nil, err
	}
	if s.state.Version == 2 {
		if err = restore(raw, &s.state); err != nil {
			return nil, err
		}
	} else if s.state.Version != 1 {
		return nil, errors.New("unsupported ledger")
	}
	if err = normalize(&s.state); err != nil {
		return nil, err
	}
	return s, nil
}

// Publish only after a fully written snapshot replaces the old file.
func (s *Store) save(next Record) error {
	raw, err := encode(next)
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(s.path), ".dock-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(raw); err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	if err = os.Rename(f.Name(), s.path); err != nil {
		return err
	}
	s.state = next
	return nil
}
func summarize(d Record, order string) View {
	v := View{Ordered: d.Orders[order], Events: []Event{}, Issues: map[string]int{}}
	for _, e := range d.Events {
		if e.Order != order {
			continue
		}
		v.Events = append(v.Events, e)
		v.Received += e.Units
		if e.Damaged > 0 {
			v.Issues[e.ID] = e.Damaged
		}
	}
	v.Open = v.Ordered - v.Received
	return v
}
func (s *Store) Read(order string) (View, int) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if _, ok := s.state.Orders[order]; !ok {
		return View{}, 404
	}
	return summarize(s.state, order), 200
}

var timestamp = regexp.MustCompile(`^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$`)

func (s *Store) Check(in Input) int {
	s.mu.RLock()
	defer s.mu.RUnlock()
	return s.checkLocked(in)
}
func (s *Store) checkLocked(in Input) int {
	t, valid := in.validate()
	if !valid {
		return 400
	}
	remaining, ok := s.state.Orders[in.Order]
	if !ok {
		return 404
	}
	for _, e := range s.state.Events {
		if e.Order == in.Order {
			remaining -= e.Units
		}
		if e.ID == in.ID {
			previous, _ := time.Parse(time.RFC3339, e.At)
			if previous.Equal(t) && e.Order == in.Order && e.Units == in.Units && e.Damaged == in.Damaged {
				return 200
			}
			return 409
		}
	}
	if in.Units > remaining {
		return 409
	}
	return 201
}

// Revalidate capacity and identity after the network round trip.
func (s *Store) Add(in Input) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	if code := s.checkLocked(in); code != 201 {
		return code
	}
	t, _ := time.Parse(time.RFC3339, in.At)
	next := s.state
	next.Events = append(next.Events, Event{Input: in, Day: t.In(china).Format(time.DateOnly)})
	if s.save(next) != nil {
		return 500
	}
	return 201
}
func (s *Store) Ack(id string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !ident.MatchString(id) {
		return 400
	}
	for i, e := range s.state.Events {
		if e.ID != id {
			continue
		}
		if e.Ack {
			return 200
		}
		next := s.state
		next.Events = append([]Event(nil), next.Events...)
		next.Events[i].Ack = true
		if s.save(next) != nil {
			return 500
		}
		return 200
	}
	return 404
}

func (s *Store) OrderIDs() []string {
	s.mu.RLock()
	defer s.mu.RUnlock()
	ids := make([]string, 0, len(s.state.Orders))
	for id := range s.state.Orders {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	return ids
}

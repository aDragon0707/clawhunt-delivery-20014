package ledger

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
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
	mu    sync.Mutex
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
	if err = json.Unmarshal(raw, &s.state); err != nil {
		return nil, err
	}
	if s.state.Version != 1 {
		return nil, errors.New("unsupported ledger")
	}
	return s, nil
}

// Publish only after a fully written snapshot replaces the old file.
func (s *Store) save(next Record) error {
	raw, err := json.Marshal(next)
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
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.state.Orders[order]; !ok {
		return View{}, 404
	}
	return summarize(s.state, order), 200
}
func (s *Store) Add(in Input) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	t, err := time.Parse(time.RFC3339, in.At)
	if err != nil || !ident.MatchString(in.ID) || in.Units <= 0 || in.Damaged < 0 || in.Damaged > in.Units {
		return 400
	}
	if _, ok := s.state.Orders[in.Order]; !ok {
		return 404
	}
	for _, e := range s.state.Events {
		if e.ID == in.ID {
			if e.Input == in {
				return 200
			}
			return 409
		}
	}
	if in.Units > summarize(s.state, in.Order).Open {
		return 409
	}
	next := s.state
	next.Events = append(next.Events, Event{Input: in, Day: t.In(china).Format(time.DateOnly)})
	if s.save(next) != nil {
		return 500
	}
	return 201
}

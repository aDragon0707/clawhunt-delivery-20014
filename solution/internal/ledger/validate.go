package ledger

import (
	"encoding/json"
	"errors"
	"time"
)

func (in Input) validate() (time.Time, bool) {
	t, err := time.Parse(time.RFC3339, in.At)
	valid := err == nil && timestamp.MatchString(in.At) && ident.MatchString(in.Order) && ident.MatchString(in.ID) && in.Units > 0 && in.Damaged >= 0 && in.Damaged <= in.Units
	return t, valid
}

// Check the entire transfer before exposing a listener. The day on older
// exports is only a cached value and may be stale.
func normalize(d *Record) error {
	if d.Orders == nil || d.Events == nil {
		return errors.New("incomplete ledger")
	}
	left := make(map[string]int)
	for order, qty := range d.Orders {
		if !ident.MatchString(order) || qty <= 0 {
			return errors.New("invalid order")
		}
		left[order] = qty
	}
	seen := make(map[string]bool)
	for i, e := range d.Events {
		t, valid := e.validate()
		if !valid || seen[e.ID] || e.Units > left[e.Order] {
			return errors.New("invalid batch in ledger")
		}
		left[e.Order] -= e.Units
		seen[e.ID] = true
		d.Events[i].Day = t.In(china).Format(time.DateOnly)
	}
	return nil
}

// Distinguish required zero-valued fields from missing or null input before
// decoding into value types. Both 1970-01-01T00:00:00Z and ack=false are valid.
func checkTransfer(raw []byte) error {
	type fields struct {
		Damaged *int
		Ack     *bool
		Unix    *int64
		Offset  *int
	}
	var doc struct {
		Version  int
		Events   []fields
		Timeline []fields
	}
	if err := json.Unmarshal(raw, &doc); err != nil {
		return err
	}
	rows := doc.Events
	if doc.Version == 2 {
		rows = doc.Timeline
	} else if doc.Timeline != nil {
		return errors.New("unexpected timeline in legacy ledger")
	}
	for _, row := range rows {
		if row.Damaged == nil || row.Ack == nil {
			return errors.New("incomplete inspection record")
		}
		if doc.Version == 2 && (row.Unix == nil || row.Offset == nil) {
			return errors.New("incomplete instant")
		}
	}
	return nil
}

package main

import (
	"bytes"
	"context"
	"dock.local/arrival/internal/ledger"
	"encoding/json"
	"net/http"
	"time"
)

// Inspection is read-only. A 202 admits a candidate, never reserves stock.
func inspect(parent context.Context, gate, trace string, input ledger.Input) int {
	ctx, cancel := context.WithTimeout(parent, 650*time.Millisecond)
	defer cancel()
	body, _ := json.Marshal(input)
	req, err := http.NewRequestWithContext(ctx, "POST", gate+"/inspect", bytes.NewReader(body))
	if err != nil {
		return 502
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Trace", trace)
	client := http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, err := client.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return 504
		}
		return 502
	}
	defer res.Body.Close()
	if res.StatusCode != 202 {
		return 502
	}
	return 202
}

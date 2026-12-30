package main

import (
	"bytes"
	"dock.local/arrival/internal/ledger"
	_ "embed"
	"encoding/json"
	"html/template"
	"io"
	"net/http"
)

//go:embed index.html
var page []byte

func send(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v)
}
func decode(w http.ResponseWriter, r *http.Request, v any) bool {
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192))
	d.DisallowUnknownFields()
	if d.Decode(v) != nil || d.Decode(new(any)) != io.EOF {
		send(w, 400, "invalid input")
		return false
	}
	return true
}
func routes(path, gate string) (http.Handler, error) {
	s, err := ledger.Open(path)
	if err != nil {
		return nil, err
	}
	// Purchase orders are immutable for the lifetime of an imported ledger.
	tmpl, err := template.New("arrival").Parse(string(page))
	if err != nil {
		return nil, err
	}
	var document bytes.Buffer
	if err = tmpl.Execute(&document, s.OrderIDs()); err != nil {
		return nil, err
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(document.Bytes())
	})
	mux.HandleFunc("GET /v1/orders/{order}", func(w http.ResponseWriter, r *http.Request) {
		v, status := s.Read(r.PathValue("order"))
		send(w, status, v)
	})
	receive := func(w http.ResponseWriter, r *http.Request) {
		// Absent and null damage must not become zero-damage claims.
		input := ledger.Input{Damaged: -1}
		if !decode(w, r, &input) {
			return
		}
		code := s.Check(input)
		if code == 201 {
			code = inspect(r.Context(), gate, r.Header.Get("X-Trace"), input)
			if code == 202 {
				code = s.Add(input)
			}
		}
		send(w, code, http.StatusText(code))
	}
	mux.HandleFunc("POST /v1/receipts", receive)
	mux.HandleFunc("POST /v2/receipts", receive)
	mux.HandleFunc("GET /v2/orders/{order}", func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query()
		v, status := s.Query(r.PathValue("order"), q.Get("zone"), q.Get("day"))
		send(w, status, v)
	})
	mux.HandleFunc("GET /admin/schema", func(w http.ResponseWriter, r *http.Request) {
		send(w, 200, map[string]int{"version": s.Version()})
	})
	mux.HandleFunc("POST /admin/schema", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Version int `json:"version"`
		}
		if !decode(w, r, &req) {
			return
		}
		status := s.Migrate(req.Version)
		send(w, status, http.StatusText(status))
	})
	mux.HandleFunc("POST /acks", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			ID string `json:"id"`
		}
		if !decode(w, r, &req) {
			return
		}
		code := s.Ack(req.ID)
		send(w, code, http.StatusText(code))
	})
	return mux, nil
}

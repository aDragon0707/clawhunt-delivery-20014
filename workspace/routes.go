package main

import (
	"dock.local/arrival/internal/ledger"
	_ "embed"
	"encoding/json"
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
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(page)
	})
	mux.HandleFunc("GET /v1/orders/{order}", func(w http.ResponseWriter, r *http.Request) {
		v, status := s.Read(r.PathValue("order"))
		send(w, status, v)
	})
	mux.HandleFunc("POST /v1/receipts", func(w http.ResponseWriter, r *http.Request) {
		var input ledger.Input
		if !decode(w, r, &input) {
			return
		}
		code := s.Add(input)
		send(w, code, http.StatusText(code))
	})
	return mux, nil
}

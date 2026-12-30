package main

import (
	"flag"
	"log"
	"net"
	"net/http"
	"os"
	"time"
	_ "time/tzdata"
)

func main() {
	db := flag.String("db", "dock.json", "private ledger")
	gate := flag.String("gate", "", "inspection service")
	ready := flag.String("ready", "ready", "loopback address file")
	flag.Parse()
	handler, err := routes(*db, *gate)
	if err != nil {
		log.Fatal(err)
	}
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		log.Fatal(err)
	}
	if err = os.WriteFile(*ready, []byte(ln.Addr().String()), 0600); err != nil {
		log.Fatal(err)
	}
	server := http.Server{Handler: handler, ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 6 * time.Second, WriteTimeout: 6 * time.Second}
	log.Fatal(server.Serve(ln))
}

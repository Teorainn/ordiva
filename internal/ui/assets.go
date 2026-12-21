//go:build !js

// Package ui bundles the production Vite build into the native Host.
package ui

import (
	"embed"
	"io/fs"
	"net/http"
)

//go:embed all:*
var bundle embed.FS

func Handler() http.Handler {
	site, err := fs.Sub(bundle, "site")
	if err != nil {
		panic(err)
	}
	return http.FileServer(http.FS(site))
}
func Ready() bool { _, err := bundle.Open("site/index.html"); return err == nil }

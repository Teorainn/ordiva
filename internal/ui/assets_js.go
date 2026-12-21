package ui

import "net/http"

// In a static deployment the browser loads assets directly from its origin.
func Handler() http.Handler { return http.NotFoundHandler() }

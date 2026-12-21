// Static WebAssembly Host. A JS request returns immediately so IndexedDB
// callbacks can run while Go waits for the transaction to commit.
package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"syscall/js"

	"ordiva/internal/host"
)

func main() {
	s, err := host.Start("", nil)
	if err != nil {
		js.Global().Call("ordivaReady", "", err.Error())
		return
	}
	ctx, cancel := context.WithCancel(context.Background())
	s.Stop = cancel
	go s.Ticker(ctx)
	handler := s.Handler(true)
	key := s.NewHost()
	api := js.FuncOf(func(_ js.Value, args []js.Value) any {
		path, body, done := args[0].String(), args[1].String(), args[2]
		go func() {
			method := "GET"
			if body != "" {
				method = "POST"
			}
			req, err := http.NewRequest(method, "http://localhost/api/"+path, strings.NewReader(body))
			if err != nil || path == "stream" || ctx.Err() != nil {
				done.Invoke(400, `{"Message":"本地会话不可用"}`)
				return
			}
			req.Header.Set("Authorization", "Bearer "+key)
			req.Header.Set("Content-Type", "application/json")
			res := httptest.NewRecorder()
			handler.ServeHTTP(res, req)
			done.Invoke(res.Code, res.Body.String())
		}()
		return nil
	})
	js.Global().Set("ordivaRequest", api)
	js.Global().Call("ordivaReady", key, "")
	select {}
}

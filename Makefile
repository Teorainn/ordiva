.PHONY: build web test qa package

build: web
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -buildvcs=false -ldflags="-s -w" -o out/Ordiva ./cmd/ordiva

web:
	cd frontend && npm run build

test:
	go vet ./...
	go test -count=1 ./...
	cd frontend && npm run check
	python3 tests/reference.py

# Throwaway host profiles only. The two-client test defaults to loopback.
qa: build test
	python3 tests/gui_smoke.py
	python3 tests/gui_layout.py
	python3 tests/gui_map.py
	python3 tests/gui_systems.py
	python3 tests/gui_logistics.py
	python3 tests/gui_worlds.py
	python3 tests/gui_lan.py

package: build
	python3 scripts/package.py

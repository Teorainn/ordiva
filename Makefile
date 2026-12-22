.PHONY: build client test qa package

build: client
	CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -buildvcs=false -ldflags="-s -w" -o out/Ordiva ./cmd/ordiva

client:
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
	python3 tests/gui_provider.py
	python3 tests/gui_i18n.py

package: build
	python3 scripts/package.py

.PHONY: desktop windows linux macos ios web platforms
desktop windows linux macos ios web:
	python3 scripts/build.py $@

platforms:
	python3 scripts/build.py all

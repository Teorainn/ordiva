.PHONY: build web test
web:
	cd frontend && npm run build
build: web
	go build -trimpath -o out/Ordiva ./cmd/ordiva
test:
	go test ./...
	cd frontend && npm run check

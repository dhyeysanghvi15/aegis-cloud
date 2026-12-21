.PHONY: check validate snapshot stress test fmt stream verify warehouse web start stop

check: fmt validate test

fmt:
	ruff check aegis tests scripts warehouse
	ruff format --check aegis tests scripts warehouse
	test -z "$$(cd collector && gofmt -l .)"

validate:
	python -m aegis.cli build --output build/snapshot.json
	cmp build/snapshot.json web/public/snapshot.json
	python -m aegis.report > build/decision-report.json
	cmp build/decision-report.json web/public/decision-report.json
	cmp build/decision-report.json docs/decision-report.json

test:
	python -m pytest -q
	cd collector && go mod verify && go vet ./... && go test -race ./...
	opa check --strict policy
	opa test policy

snapshot:
	python -m aegis.cli build
	$(MAKE) stress

stress:
	python -m aegis.report > docs/decision-report.json
	cp docs/decision-report.json web/public/decision-report.json

stream:
	bash scripts/stream-smoke.sh

verify:
	bash scripts/stack-smoke.sh

warehouse:
	mkdir -p build
	bash warehouse/check.sh --out build/warehouse.json

web:
	cd web && npm ci && npm run typecheck && npm run build && npm test

start:
	docker compose up -d --build --wait api prometheus grafana

stop:
	docker compose down

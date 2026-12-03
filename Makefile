.PHONY: up down test logs

up:
	docker compose up --build -d app

down:
	docker compose --profile test down -v

test:
	docker compose --profile test run --build --rm tests

logs:
	docker compose logs -f app

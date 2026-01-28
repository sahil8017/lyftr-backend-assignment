.PHONY: up down logs test clean help ps restart shell

# Default target
.DEFAULT_GOAL := help

help:
	@echo "============================================"
	@echo "Lyftr AI Webhook API - Available Commands"
	@echo "============================================"
	@echo ""
	@echo "  make up        - Start the service (build + run in detached mode)"
	@echo "  make down      - Stop and remove containers + volumes"
	@echo "  make logs      - Follow service logs"
	@echo "  make ps        - Show running containers"
	@echo "  make restart   - Restart the service"
	@echo "  make test      - Run pytest test suite"
	@echo "  make shell     - Open shell in running container"
	@echo "  make clean     - Clean up build artifacts and database"
	@echo "  make help      - Show this help message"
	@echo ""
	@echo "Prerequisites:"
	@echo "  - Docker and Docker Compose installed"
	@echo "  - WEBHOOK_SECRET environment variable set"
	@echo ""
	@echo "Example:"
	@echo "  export WEBHOOK_SECRET='my-secret-key'"
	@echo "  make up"
	@echo ""

up:
	@echo "🚀 Starting Lyftr AI Webhook Service..."
	@if [ -z "$$WEBHOOK_SECRET" ]; then \
		echo "❌ ERROR: WEBHOOK_SECRET environment variable not set"; \
		echo "Please set it: export WEBHOOK_SECRET='your-secret-here'"; \
		exit 1; \
	fi
	@echo "✓ WEBHOOK_SECRET is set"
	docker compose up -d --build
	@echo "⏳ Waiting for service to be ready..."
	@sleep 5
	@curl -sf http://localhost:8000/health/ready > /dev/null && \
		echo "✅ Service is ready at http://localhost:8000" || \
		echo "⚠️  Service failed to start (check logs with 'make logs')"

down:
	@echo "🛑 Stopping service..."
	docker compose down -v
	@echo "✅ Service stopped"

logs:
	@echo "📋 Following logs (Ctrl+C to exit)..."
	docker compose logs -f api

ps:
	@echo "📊 Container Status:"
	docker compose ps

restart: down up

shell:
	@echo "🐚 Opening shell in container..."
	docker compose exec api /bin/bash

test:
	@echo "🧪 Running test suite..."
	@if [ -z "$$WEBHOOK_SECRET" ]; then \
		echo "Setting test WEBHOOK_SECRET..."; \
		export WEBHOOK_SECRET='test-secret-123'; \
	fi
	python -m pytest tests/ -v --tb=short

clean:
	@echo "🧹 Cleaning up..."
	docker compose down -v 2>/dev/null || true
	rm -rf data/
	rm -rf __pycache__/
	rm -rf app/__pycache__/
	rm -rf tests/__pycache__/
	rm -rf .pytest_cache/
	rm -f app.db
	rm -f app.db-journal
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "✅ Cleanup complete"
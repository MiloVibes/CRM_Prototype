.PHONY: run test clean dashboard

PYTHON = PYTHONPATH=src python3

run:
	$(PYTHON) -m crm_pipeline.pipeline
	$(PYTHON) -m crm_pipeline.dashboard
	@echo "\n✓ Pipeline complete. Open reports/dashboard.html"

test:
	$(PYTHON) -m pytest tests/ -v

dashboard:
	$(PYTHON) -m crm_pipeline.dashboard

clean:
	rm -rf data/ reports/ .pytest_cache __pycache__ src/crm_pipeline/__pycache__

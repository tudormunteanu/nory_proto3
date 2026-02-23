.PHONY: run lint

run:
	rm ../data/db/prototype3.duckdb && time python run.py --runs 3

lint:
	black run.py src
	python -m isort --profile black run.py src
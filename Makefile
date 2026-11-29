.PHONY: demo run test limpiar

demo:
	python -m app.importar --demo

run:
	python -m app

test:
	python -m pytest -q

limpiar:
	python cleanup.py

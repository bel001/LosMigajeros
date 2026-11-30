.PHONY: demo run test entrega copilot reiniciar-demo limpiar

demo:
	python -m app.importar --demo

run:
	python -m app

test:
	python -m pytest -q

entrega:
	python -m app.entrega

copilot:
	python -m app.agente --base datos_locales/ficticio/pulse.db

reiniciar-demo:
	python -m app.importar --demo --base datos_locales/ficticio/pulse.db --reiniciar

limpiar:
	python cleanup.py

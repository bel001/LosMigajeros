# Demostración pública de PULSE AI: SOLO datos ficticios (docs/DESPLIEGUE.md).
# Los datos de Millennium nunca entran a la imagen: .dockerignore excluye datos_locales/ y outputs/.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PULSE_DEMO_PUBLICA=1 PULSE_BASE=/tmp/pulse/pulse.db

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requisitos/app.txt
COPY modelo/requirements.txt requisitos/modelo.txt
RUN pip install -r requisitos/app.txt -r requisitos/modelo.txt
COPY . .
RUN useradd --create-home pulse && chown -R pulse /app
USER pulse

# Cada arranque genera datos ficticios nuevos: la demo se reinicia sola (las cuentas de acceso rápido son públicas).
CMD python -m app.importar --demo --base "$PULSE_BASE" --reiniciar && python -m app --base "$PULSE_BASE"

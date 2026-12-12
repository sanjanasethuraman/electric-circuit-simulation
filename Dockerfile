FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY circuit_sim/ ./circuit_sim/

USER 65532:65532
ENTRYPOINT ["python", "-m", "circuit_sim"]

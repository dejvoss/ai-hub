# 3.13, nie 3.12 ani 3.14: trzymamy zgodność z host-devem (scripts/_srodowisko.sh
# wymusza 3.13 z tego samego powodu), a 3.14 wywala build pydantic-core i jiter.
FROM python:3.13-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

# uv zamiast pipa: ten sam requirements.txt, instalacja kilkanaście razy
# szybsza. Nie wprowadza drugiego pliku z zależnościami - pyproject i lockfile
# przy tej liczbie paczek dokładałyby obowiązków, nie pewności.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
COPY requirements.txt .
RUN uv pip install --system --no-cache -r requirements.txt

COPY . .

ENV HUB_DATA_DIR=/data
ENV HUB_PORT=8000
VOLUME ["/data"]

EXPOSE 8000

# Docker sam sprawdzi, czy aplikacja odpowiada. `docker compose ps` pokaże
# wtedy "healthy" albo "unhealthy" - bez zgadywania, czy problem jest
# w aplikacji, czy w mapowaniu portów.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -fsS "http://localhost:${HUB_PORT}/healthz" || exit 1

# sh -c, żeby ${HUB_PORT} był podstawiony w czasie uruchomienia
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${HUB_PORT}"]

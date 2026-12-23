#!/usr/bin/env bash
# Uruchomienie BEZ Dockera. Gdy Docker sprawia problemy, zacznij od tego -
# sprawdzisz, czy sama aplikacja działa, zanim zaczniesz walczyć z kontenerami.
set -e

cd "$(dirname "$0")"

# shellcheck source=scripts/_srodowisko.sh
. ./scripts/_srodowisko.sh
przygotuj_srodowisko "$(pwd)"

zainstaluj() {
  if command -v uv > /dev/null 2>&1; then
    uv pip install -q "$@"
  else
    pip install -q "$@"
  fi
}

[ -f .env ] || cp .env.example .env
# Pliki wczytuje core/config.py - tutaj tylko po to, żeby zmienne widziały
# też polecenia uruchamiane obok (np. HUB_HOST_PORT niżej). W bashu wygrywa
# ostatnie przypisanie, więc plik profilu idzie PO wspólnym - efekt ten sam
# co w config.py, gdzie wygrywa pierwsze.
set -a
. ./.env
export HUB_PROFILE="${HUB_PROFILE:-demo}"
[ -f "./.env.${HUB_PROFILE}" ] && . "./.env.${HUB_PROFILE}"
set +a

# faster-whisper jest w requirements zakomentowany, bo obraz CPU i profil demo
# go nie potrzebują, a waży kilkaset megabajtów. Profil local bez niego nie
# potrafi transkrybować - więc dokładamy go dokładnie wtedy, gdy jest potrzebny.
if [ "$HUB_PROFILE" = "local" ] && ! python -c "import faster_whisper" 2>/dev/null; then
  echo "Profil local: instaluję faster-whisper (jednorazowo, ~500 MB)..."
  # faster-whisper 1.1.0 importuje `requests`, ale sam go NIE deklaruje - liczył na to,
# że przyjdzie razem z huggingface_hub. W wersji 1.x hub porzucił requests na rzecz
# httpx, więc zależność zniknęła po cichu i biblioteka wywala się dopiero przy
# pierwszej transkrypcji. Dlatego instalujemy go jawnie.
  zainstaluj faster-whisper==1.1.0 requests
fi

PORT="${HUB_HOST_PORT:-8010}"

echo
echo "AI Hub startuje na http://localhost:${PORT}  (profil: ${HUB_PROFILE})"
echo

exec uvicorn main:app --host 0.0.0.0 --port "${PORT}" --reload

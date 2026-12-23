#!/usr/bin/env bash
# Wszystkie suity naraz. CLAUDE.md wymaga, żeby przechodziły przed każdym
# commitem - łatwiej tego dopilnować jednym poleceniem niż czterema.
set -uo pipefail
KATALOG="$(cd "$(dirname "$0")/.." && pwd)"

# shellcheck source=scripts/_srodowisko.sh
. "${KATALOG}/scripts/_srodowisko.sh"
przygotuj_srodowisko "$KATALOG"

bledy=0
for plik in tests/test_*.py; do
    echo "── $(basename "$plik")"
    if ! python "$plik"; then
        bledy=$((bledy + 1))
    fi
done

if [ "$bledy" -gt 0 ]; then
    echo "NIE PRZESZŁO: $bledy z $(ls tests/test_*.py | wc -l) suit"
    exit 1
fi
echo "Wszystkie suity przeszły."

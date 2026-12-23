# Wspólne dla start.sh i scripts/test.sh: WŁASNE środowisko projektu.
#
# Dlaczego nie po prostu `python3`: bez własnego .venv polecenie trafia na
# cokolwiek jest akurat na ścieżce - łącznie z venvem zupełnie innego projektu,
# który ma część zależności, a części nie. Efekt to ModuleNotFoundError
# wskazujący na cudzy katalog, czyli najgorszy możliwy trop.

przygotuj_srodowisko() {
  local katalog="$1"
  cd "$katalog"

  if [ ! -d .venv ]; then
    echo "Tworzę środowisko wirtualne (Python 3.13, jednorazowo)..."
    # Wymuszamy 3.13, nie „co znajdziesz pod python3". Powód: niektóre
    # zależności (pydantic-core i jiter) nie budują się jeszcze na 3.14
    # - PyO3 nie wspiera, a CPython 3.14 usunął stare PyUnicode_* API,
    # którego jiter używa wprost. Systemowy `python3` może już wskazywać
    # na 3.14 (zwłaszcza na świeżym Debianie/Fedorze), więc bez tego kroku
    # cała suita leci w kompilację ze źródła i gaśnie. 3.13 jest obecnie
    # najnowszym Pythonem, który te paczki trzymają we wheelu.
    #
    # Kolejność prób: uv (sam ściągnie Pythona, jeśli go nie ma) → python3.13
    # na PATH → komunikat z instrukcją. `python3` bez numeru NIE JEST tu
    # fallbackiem, bo wywaliłoby to cały sens tej funkcji.
    if command -v uv > /dev/null 2>&1; then
      uv venv --python 3.13 .venv
    elif command -v python3.13 > /dev/null 2>&1; then
      python3.13 -m venv .venv
    else
      echo "Potrzebny Python 3.13. Zainstaluj jednym z:" >&2
      echo "  uv: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
      echo "  Debian/Ubuntu: sudo apt install python3.13 python3.13-venv" >&2
      echo "  Fedora: sudo dnf install python3.13" >&2
      exit 1
    fi
  fi

  # shellcheck disable=SC1091
  . .venv/bin/activate

  # Instalujemy tylko wtedy, gdy requirements.txt się zmienił - inaczej każde
  # uruchomienie testów płaciłoby kilka sekund za nic.
  local suma stempel=".venv/.zaleznosci"
  suma=$(sha256sum requirements.txt | cut -d" " -f1)
  if [ "$(cat "$stempel" 2>/dev/null)" != "$suma" ]; then
    echo "Instaluję zależności..."
    if command -v uv > /dev/null 2>&1; then
      uv pip install -q -r requirements.txt
    else
      pip install -q --upgrade pip
      pip install -q -r requirements.txt
    fi
    echo "$suma" > "$stempel"
  fi
}

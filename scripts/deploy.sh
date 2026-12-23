#!/usr/bin/env bash
set -euo pipefail

# ═══════════════════════════════════════════════════════════════
#  Wdrożenie na serwer: rsync + restart kontenerów przez SSH.
#  Wysyłamy tylko to, czego potrzebuje profil `cloud`.
#  .env i data/ są wyłączone w .rsyncignore i ZOSTAJĄ na serwerze -
#  to tam żyją klucze i baza, których nie ma w repo.
#
#  Konfiguracja: scripts/deploy.env (poza repo) albo zmienne środowiskowe.
#  Uruchomienie bez pytania (dla CI):  ./scripts/deploy.sh --yes
# ═══════════════════════════════════════════════════════════════

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "${PROJECT_DIR}/scripts/deploy.env" ] && . "${PROJECT_DIR}/scripts/deploy.env"

BEZ_PYTANIA=0
[ "${1:-}" = "--yes" ] && BEZ_PYTANIA=1
[ -n "${CI:-}" ] && BEZ_PYTANIA=1

: "${DEPLOY_HOST:?ustaw DEPLOY_HOST (scripts/deploy.env albo zmienna środowiskowa)}"
: "${DEPLOY_USER:?ustaw DEPLOY_USER}"
DEPLOY_PORT="${DEPLOY_PORT:-22}"
DEPLOY_KEY="${DEPLOY_KEY:-$HOME/.ssh/id_ed25519}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/ai-hub}"

SSH="ssh -i ${DEPLOY_KEY} -p ${DEPLOY_PORT} -o BatchMode=yes"
CEL="${DEPLOY_USER}@${DEPLOY_HOST}"

echo "==> Wysyłam z: $PROJECT_DIR"
echo "==> Cel:       ${CEL}:${DEPLOY_DIR} (port ${DEPLOY_PORT})"

# ── 1. Testy. Wdrożenie zepsutej wersji kosztuje więcej niż minuta czekania,
#       a suity chodzą na atrapach, więc nie potrzebują ani serwera, ani kluczy.
echo ""
echo "==> Testy przed wdrożeniem:"
log_testow=$(mktemp)
if ! "${PROJECT_DIR}/scripts/test.sh" > "$log_testow" 2>&1; then
    echo "!! Testy nie przechodzą. Wdrożenie przerwane."
    grep -E "BŁĄD|Zaliczone|NIE PRZESZŁO" "$log_testow" | tail -20
    rm -f "$log_testow"
    exit 1
fi
rm -f "$log_testow"
echo "    wszystkie suity przeszły"

# ── 2. Katalog docelowy. rsync utworzy go tylko wtedy, gdy ma prawo zapisu
#       w katalogu nadrzędnym - w /opt zwykle nie ma, i wtedy błąd rsynca
#       nie mówi wprost, o co chodzi.
if ! ${SSH} "${CEL}" "test -d ${DEPLOY_DIR}" 2>/dev/null; then
    echo ""
    echo "!! Katalog ${DEPLOY_DIR} nie istnieje na serwerze."
    echo "   Utwórz go raz, ręcznie (rsync nie ma prawa zapisu w /opt):"
    echo ""
    echo "     ssh -p ${DEPLOY_PORT} ${CEL} \\"
    echo "       'sudo mkdir -p ${DEPLOY_DIR} && sudo chown ${DEPLOY_USER}:${DEPLOY_USER} ${DEPLOY_DIR}'"
    echo ""
    exit 1
fi

# ── 2b. rsync i docker MUSZĄ być na serwerze, nie tylko u nas. Bez tego
#       rsync kończy się "connection unexpectedly closed" i kodem 12, a prawdziwy
#       powód ("rsync: nie znaleziono polecenia") przemyka jedną linijką wyżej,
#       z obcej powłoki. Docker sprawdzamy od razu - inaczej wdrożenie padnie
#       dopiero po wysłaniu wszystkich plików.
brak_narzedzi=$(${SSH} "${CEL}" "
    command -v rsync  >/dev/null 2>&1 || echo 'rsync'
    docker ps         >/dev/null 2>&1 || echo 'docker (brak pakietu albo użytkownika w grupie docker)'
" 2>/dev/null)
if [ -n "$brak_narzedzi" ]; then
    echo ""
    echo "!! Na serwerze brakuje narzędzi:"
    echo "$brak_narzedzi" | sed 's/^/     - /'
    echo ""
    echo "   Doinstaluj raz, ręcznie:"
    echo ""
    echo "     ssh -p ${DEPLOY_PORT} ${CEL} 'sudo apt-get update -qq && sudo apt-get install -y rsync'"
    echo "     ssh -p ${DEPLOY_PORT} ${CEL} 'sudo usermod -aG docker ${DEPLOY_USER}'   # potem przeloguj się"
    echo ""
    exit 1
fi

# ── 3. Najpierw na sucho - widać, co poleci i co zniknie.
echo ""
echo "==> Próba na sucho (co się zmieni):"
rsync -avz --dry-run \
    --exclude-from="${PROJECT_DIR}/.rsyncignore" \
    --delete \
    -e "${SSH}" \
    "${PROJECT_DIR}/" "${CEL}:${DEPLOY_DIR}/"

if [ "$BEZ_PYTANIA" = "0" ]; then
    echo ""
    read -rp "==> Wdrażać? [t/N] " odp
    [[ "$odp" == [tTyY] ]] || { echo "Przerwane."; exit 0; }
fi

rsync -avz \
    --exclude-from="${PROJECT_DIR}/.rsyncignore" \
    --delete \
    -e "${SSH}" \
    "${PROJECT_DIR}/" "${CEL}:${DEPLOY_DIR}/"

# ── 4. Pliki .env żyją na serwerze i nigdy stąd nie jadą (.rsyncignore).
#       Sprawdzamy je TERAZ, a nie przez czekanie na healthcheck: bez zmiennych
#       Cloudflare Access hub odmawia startu, a wtedy wdrożenie kończy się
#       dopiero po 90 sekundach komunikatem "kontener się nie zgłosił" -
#       prawdziwy powód siedzi wtedy w logach, gdzie nikt nie patrzy najpierw.
echo ""
echo "==> Sprawdzam konfigurację na serwerze..."
brakuje=$(${SSH} "${CEL}" "
    cd ${DEPLOY_DIR} 2>/dev/null || exit 0
    test -f .env      || echo '.env'
    test -f .env.cloud || echo '.env.cloud'
    grep -q '^HUB_CF_TEAM_DOMAIN=.\+' .env.cloud 2>/dev/null || echo 'HUB_CF_TEAM_DOMAIN'
    grep -q '^HUB_CF_AUD=.\+'         .env.cloud 2>/dev/null || echo 'HUB_CF_AUD'
    grep -q '^TUNNEL_TOKEN=.\+'       .env.cloud 2>/dev/null || echo 'TUNNEL_TOKEN'
")
if [ -n "$brakuje" ]; then
    echo "!! Na serwerze brakuje konfiguracji:"
    echo "$brakuje" | sed 's/^/     - /'
    echo ""
    echo "   .env       — klucze API, HUB_ADMIN_EMAILS, HUB_SECRET_KEY (wzór: .env.example)"
    echo "   .env.cloud — HUB_PROFILE=cloud, HUB_DEV_LOGIN=0, TUNNEL_TOKEN,"
    echo "                HUB_CF_TEAM_DOMAIN i HUB_CF_AUD z panelu Zero Trust."
    echo ""
    echo "   Bez dwóch ostatnich hub CELOWO odmówi startu - profil cloud"
    echo "   z samym logowaniem deweloperskim wpuszczałby każdego."
    exit 1
fi
echo "    .env i .env.cloud na miejscu"

# ── 5. Restart. Na jednych maszynach compose jest wtyczką, na innych osobnym
#       plikiem binarnym - wykrywamy zamiast zakładać.
echo "==> Restart kontenerów..."
${SSH} "${CEL}" "
    set -e
    cd ${DEPLOY_DIR}
    if docker compose version >/dev/null 2>&1; then C='docker compose'; else C='docker-compose'; fi
    \$C --profile cloud down
    \$C --profile cloud up -d --build
"

# ── 6. Kontener ma healthcheck, więc nie zgadujemy - czekamy, aż się zgłosi.
echo "==> Czekam, aż hub zgłosi się jako zdrowy..."
for _ in $(seq 1 45); do
    stan=$(${SSH} "${CEL}" "docker inspect -f '{{.State.Health.Status}}' ai-hub-cloud 2>/dev/null" || echo "brak")
    case "$stan" in
        healthy)
            echo "==> Gotowe. Hub odpowiada."
            exit 0 ;;
        unhealthy)
            echo "!! Kontener wstał, ale nie odpowiada. Ostatnie logi:"
            ${SSH} "${CEL}" "cd ${DEPLOY_DIR} && (docker compose --profile cloud logs --tail 40 hub-cloud 2>/dev/null || docker-compose --profile cloud logs --tail 40 hub-cloud)"
            exit 1 ;;
    esac
    sleep 2
done
echo "!! Kontener nie zgłosił się w ciągu 90 s. Sprawdź logi na serwerze."
exit 1

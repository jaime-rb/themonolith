#!/usr/bin/env bash
#
# Deploy the Cambridge trainer to the host named in .factory/deploy.yaml.
#
# This script is the *mechanism*. The settings (target, remote directory, port,
# env template) live in .factory/deploy.yaml, which `factory deploy` reads too,
# so the two can never disagree. Every variable below can still be overridden in
# the environment for a one-off deployment.
#
# Usage:
#   ./deploy.sh                 # sync + build + migrate + restart
#   HTTP_PORT=9000 ./deploy.sh  # override the public port
#   DEPLOY_TARGET=user@host REMOTE_DIR=/srv/cambridge ./deploy.sh
#   VOCAB_IMPORT=always ./deploy.sh   # re-import data/vocabulary (auto|always|never)
#
# Requirements on the remote host: Docker Engine 20.10+ with the Compose v2
# plugin (`docker compose`). The script never copies the local `.env`, the
# SQLite database, uploaded audio or the Whisper model cache. `data/vocabulary`
# is synced on purpose: it is content the deployment needs, supplied by the
# operator (see its NOTICE file).

set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

# Deployment settings come from the factory manifest, which is the single source
# of truth. Reading it here means changing the port is one edit, not two, and
# `factory deploy` and this script can never disagree about where to deploy.
#
# The manifest is parsed without PyYAML on purpose: this script must run on a
# machine with only bash, ssh and rsync. Only the `deploy:` block is read, and
# only scalar values, which is all the schema allows there.
MANIFEST="$ROOT_DIR/.factory/deploy.yaml"

manifest_value() {
    # $1 is the key inside the `deploy:` block.
    [ -f "$MANIFEST" ] || return 0
    awk -v key="$1" '
        /^[[:space:]]*#/ { next }
        /^deploy:[[:space:]]*$/ { inside = 1; next }
        /^[^[:space:]]/ { inside = 0 }
        inside && $0 ~ "^[[:space:]]+" key ":[[:space:]]*" {
            sub("^[[:space:]]+" key ":[[:space:]]*", "")
            sub(/[[:space:]]+$/, "")
            gsub(/^["\x27]|["\x27]$/, "")
            print
            exit
        }
    ' "$MANIFEST"
}

# Explicit environment variables win, then the manifest, then these fallbacks.
DEPLOY_TARGET="${DEPLOY_TARGET:-$(manifest_value target)}"
REMOTE_DIR="${REMOTE_DIR:-$(manifest_value remote_dir)}"
HTTP_PORT="${HTTP_PORT:-$(manifest_value http_port)}"
ENV_TEMPLATE="${ENV_TEMPLATE:-$(manifest_value env_template)}"

DEPLOY_TARGET="${DEPLOY_TARGET:-eniac@192.168.1.151}"
REMOTE_DIR="${REMOTE_DIR:-/home/eniac/cambridge}"
ENV_TEMPLATE="${ENV_TEMPLATE:-.env.docker.example}"
SSH_OPTS="${SSH_OPTS:--o ConnectTimeout=10}"

log()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m%s\033[0m\n' "$*"; }
die()  { printf '\n\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

usage() {
    sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
}

[[ "${1:-}" == "-h" || "${1:-}" == "--help" ]] && usage

command -v ssh >/dev/null 2>&1   || die "No encuentro 'ssh' en este equipo."
command -v rsync >/dev/null 2>&1 || die "No encuentro 'rsync' en este equipo."

# --- 1. Remote reachability and tooling ------------------------------------
log "Comprobando conexión con $DEPLOY_TARGET"
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" "mkdir -p '$REMOTE_DIR'" \
    || die "No puedo conectar con $DEPLOY_TARGET (revisa la clave SSH o el host)."

# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" '
    command -v docker >/dev/null 2>&1 || { echo "Docker no está instalado" >&2; exit 1; }
    docker compose version >/dev/null 2>&1 || { echo "Falta el plugin docker compose (v2)" >&2; exit 1; }
' || die "El host remoto necesita Docker Engine y el plugin 'docker compose'."

# The container user must match the host owner of the bind mounts, otherwise
# SQLite, uploaded audio and the Whisper cache end up owned by root.
# shellcheck disable=SC2086
REMOTE_IDS="$(ssh $SSH_OPTS "$DEPLOY_TARGET" 'printf "%s %s\n" "$(id -u)" "$(id -g)"')" \
    || die "No puedo leer el UID/GID remoto."
read -r REMOTE_UID REMOTE_GID <<< "$REMOTE_IDS"
[[ "$REMOTE_UID" =~ ^[0-9]+$ && "$REMOTE_GID" =~ ^[0-9]+$ ]] \
    || die "UID/GID remoto inválido: '$REMOTE_IDS'."

# --- 2. Sync the source tree ------------------------------------------------
# --delete keeps the remote tree identical to this one, except for the
# excluded runtime state (database, storage, .env), which must survive, and
# data/vocabulary, which is pushed separately without --delete: it is a
# licensed list the operator supplies and is gitignored, so a checkout without
# it must not delete the copy already on the host.
log "Sincronizando código con $DEPLOY_TARGET:$REMOTE_DIR"
rsync -az --delete --human-readable \
    --exclude='.git' \
    --exclude='.venv' \
    --exclude='node_modules' \
    --exclude='frontend/dist' \
    --exclude='frontend/.vite' \
    --exclude='database' \
    --exclude='storage' \
    --exclude='data/audio/listening' \
    --exclude='data/uploads' \
    --exclude='data/vocabulary' \
    --exclude='.env' \
    --exclude='.env.local' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='.pytest_cache' \
    --exclude='.ruff_cache' \
    --exclude='.DS_Store' \
    ./ "$DEPLOY_TARGET:$REMOTE_DIR/"

# Licensed word list (EVP). Pushed only when this checkout has it, without
# --delete: it is content the operator supplies, not generated output.
if [ -f "$ROOT_DIR/data/vocabulary/evp-british.csv" ]; then
    log "Copiando la lista de vocabulario (data/vocabulary)"
    rsync -az --human-readable \
        "$ROOT_DIR/data/vocabulary/" \
        "$DEPLOY_TARGET:$REMOTE_DIR/data/vocabulary/"
fi

# --- 3. Persistent directories and first-run .env ---------------------------
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" "
    mkdir -p '$REMOTE_DIR/storage/database' \
             '$REMOTE_DIR/storage/audio' \
             '$REMOTE_DIR/storage/uploads' \
             '$REMOTE_DIR/storage/models' \
             '$REMOTE_DIR/data/vocabulary'

    if [ ! -f '$REMOTE_DIR/.env' ]; then
        cp '$REMOTE_DIR/$ENV_TEMPLATE' '$REMOTE_DIR/.env'
        echo "Creado $REMOTE_DIR/.env desde $ENV_TEMPLATE"
    fi
"

# Resolve the effective public port: explicit env var, then remote .env,
# then the compose default.
if [[ -z "$HTTP_PORT" ]]; then
    # shellcheck disable=SC2086
    HTTP_PORT="$(ssh $SSH_OPTS "$DEPLOY_TARGET" \
        "sed -n 's/^CAMBRIDGE_HTTP_PORT=//p' '$REMOTE_DIR/.env' | tail -n 1" || true)"
    HTTP_PORT="${HTTP_PORT//[[:space:]]/}"
    HTTP_PORT="${HTTP_PORT:-8081}"
fi
[[ "$HTTP_PORT" =~ ^[0-9]+$ ]] || die "HTTP_PORT inválido: '$HTTP_PORT'."

# --- 4. Back up a running database before replacing the container -----------
# SQLite's online backup API is safe while the app is serving requests.
if ssh $SSH_OPTS "$DEPLOY_TARGET" \
    "cd '$REMOTE_DIR' && docker compose ps --status running --services 2>/dev/null | grep -qx backend"; then
    log "Copia de seguridad de la base de datos"
    ssh $SSH_OPTS "$DEPLOY_TARGET" "cd '$REMOTE_DIR' && docker compose exec -T backend python -c '
import datetime
import pathlib
import sqlite3

folder = pathlib.Path(\"/app/database/backups\")
folder.mkdir(parents=True, exist_ok=True)
target = folder / (\"pre-deploy-\" + datetime.datetime.now().strftime(\"%Y%m%d-%H%M%S\") + \".db\")
source = sqlite3.connect(\"/app/database/cambridge.db\")
copy = sqlite3.connect(target)
source.backup(copy)
copy.close()
source.close()

for old in sorted(folder.glob(\"pre-deploy-*.db\"))[:-10]:
    old.unlink()
print(target)
'" || printf 'Aviso: no se pudo crear la copia de seguridad; continúo.\n' >&2
fi

# --- 5. Build, migrate and restart -----------------------------------------
log "Construyendo imágenes"
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" \
    "cd '$REMOTE_DIR' && \
     CAMBRIDGE_UID='$REMOTE_UID' CAMBRIDGE_GID='$REMOTE_GID' \
     docker compose build"

# Schema changes cannot come from `create_all` (it adds tables, never columns),
# so the pending Alembic migrations run once against the mounted database. The
# old backend is stopped first: a table rebuild must not race a live reader.
# scripts/migrate_database.py is idempotent and handles a database that was
# created by the app without an Alembic revision.
log "Actualizando el esquema de la base de datos"
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" "
    cd '$REMOTE_DIR'
    docker compose stop backend >/dev/null 2>&1 || true
    docker compose run --rm -T --no-deps backend \
        python /app/scripts/migrate_database.py
" || die "La migración de la base de datos ha fallado. Revisa el error anterior; el backup está en storage/database/backups."

log "Levantando contenedores"
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" \
    "cd '$REMOTE_DIR' && \
     CAMBRIDGE_UID='$REMOTE_UID' CAMBRIDGE_GID='$REMOTE_GID' CAMBRIDGE_HTTP_PORT='$HTTP_PORT' \
     docker compose up -d --remove-orphans"

# --- 6. Wait for the public endpoint ---------------------------------------
log "Esperando a que responda http://127.0.0.1:$HTTP_PORT/api/health"
# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" "
    cd '$REMOTE_DIR'
    for _ in \$(seq 1 60); do
        if docker compose exec -T frontend \
            wget -qO- http://127.0.0.1/api/health >/dev/null 2>&1; then
            exit 0
        fi
        sleep 2
    done
    exit 1
" || die "El servicio no respondió. Revisa: ssh $DEPLOY_TARGET \"cd $REMOTE_DIR && docker compose logs --tail=100\""

# shellcheck disable=SC2086
ssh $SSH_OPTS "$DEPLOY_TARGET" \
    "cd '$REMOTE_DIR' && docker compose exec -T backend curl -fsS http://127.0.0.1:8000/api/health" || true

# --- 7. Vocabulary list ------------------------------------------------------
# data/vocabulary is content, not runtime state: without importing it the word
# review screen of a fresh deployment has nothing to review. The import is
# idempotent, but a re-import replaces each entry's stored definition with the
# file's (the EVP CSV has none), erasing definitions generated in the app, so
# the default runs it only when the table is empty.
#
#   VOCAB_IMPORT=auto   (default) seed an empty database
#   VOCAB_IMPORT=always re-import the file (app-generated definitions are lost)
#   VOCAB_IMPORT=never  do not touch the vocabulary table
VOCAB_IMPORT="${VOCAB_IMPORT:-auto}"
case "$VOCAB_IMPORT" in
    never|skip|no)
        log "Lista de vocabulario: omitida (VOCAB_IMPORT=$VOCAB_IMPORT)"
        ;;
    *)
        extra=""
        if [ "$VOCAB_IMPORT" != "always" ] && [ "$VOCAB_IMPORT" != "force" ]; then
            extra="--if-empty"
        fi
        log "Importando la lista de vocabulario"
        # shellcheck disable=SC2086
        ssh $SSH_OPTS "$DEPLOY_TARGET" "
            cd '$REMOTE_DIR'
            if [ ! -f data/vocabulary/evp-british.csv ]; then
                echo 'Sin data/vocabulary/evp-british.csv en el host: se omite la importación.'
                exit 0
            fi
            docker compose exec -T backend python /app/scripts/import_wordlist.py \\
                --file /app/data/vocabulary/evp-british.csv \\
                --source 'EVP Online' \\
                --source-ref 'https://englishprofile.org' $extra
        " || die "No se pudo importar la lista de vocabulario. Usa VOCAB_IMPORT=never para omitirla."

        # Report what the app will actually offer, which is the active rows.
        ssh $SSH_OPTS "$DEPLOY_TARGET" \
            "cd '$REMOTE_DIR' && docker compose exec -T backend python -" <<'PY' || true
import sqlite3

connection = sqlite3.connect("/app/database/cambridge.db")
active = connection.execute(
    "SELECT COUNT(*) FROM vocabulary_entries WHERE active = 1"
).fetchone()[0]
connection.close()
print(f"Palabras activas: {active}")
PY
        ;;
esac

# Drop the previous image layers left behind by the rebuild.
ssh $SSH_OPTS "$DEPLOY_TARGET" "docker image prune -f >/dev/null 2>&1" || true

HOST_ONLY="${DEPLOY_TARGET#*@}"
HOST_ONLY="${HOST_ONLY%%:*}"
printf '\n'
ok "Despliegue completado: http://$HOST_ONLY:$HTTP_PORT"
printf 'Logs: ssh %s "cd %s && docker compose logs -f"\n' "$DEPLOY_TARGET" "$REMOTE_DIR"

# Deployment

Este proyecto vive en la AI Factory en `projects/cambridge/`. Su despliegue es
**suyo**: la fábrica no conoce los detalles de este proyecto, solo lee el
manifiesto y ejecuta el mecanismo que declara.

## El manifiesto manda

`.factory/deploy.yaml` es la única fuente de la configuración de despliegue:

```yaml
deploy:
  mechanism: script
  script: deploy.sh
  target: eniac@192.168.1.151
  remote_dir: /home/eniac/cambridge
  http_port: 8081
  storage_dir: storage
  env_template: .env.docker.example
  backup: { enabled: true, keep: 10 }
  post_deploy: [migrate-database, vocabulary-import]
```

Hay dos consumidores del mismo archivo, y por eso no pueden contradecirse:

- `factory deploy --id cambridge` (desde la raíz del monorepo) lee el manifiesto y
  ejecuta el script con esas variables en el entorno.
- `deploy.sh` lee el mismo archivo para sus valores por defecto.

Cambiar el puerto es una edición, no dos. Las variables de entorno explícitas
siguen teniendo prioridad sobre el manifiesto:

```bash
HTTP_PORT=9000 ./deploy.sh
DEPLOY_TARGET=otro@192.168.1.20 REMOTE_DIR=/srv/cambridge ./deploy.sh
```

Despliegue doméstico en un único host con Docker Compose. El navegador solo habla
con Nginx; Nginx sirve el frontend compilado y reenvía `/api` al contenedor
FastAPI. Así no hay CORS y el frontend sigue usando rutas relativas.

```text
navegador :8081
      │
      ▼
┌───────────────────────────┐
│ frontend (nginx)          │
│  /        → dist/         │
│  /api/*   → backend:8000  │
└───────────┬───────────────┘
            │ red interna de compose
            ▼
┌───────────────────────────┐
│ backend (uvicorn)         │
│  SQLite, faster-whisper   │
└───────────────────────────┘
```

## Arranque manual en el host

```bash
cp .env.docker.example .env     # primera vez
mkdir -p storage/{database,audio,uploads,models}
docker compose up -d --build
```

La app queda en `http://192.168.1.151:8081` y la documentación de la API en
`/docs`.

> Los bind mounts deben existir y pertenecer al usuario que ejecuta Compose.
> El `deploy.sh` los crea por ti; si arrancas a mano, usa los `mkdir -p`
> anteriores. El backend corre con el UID/GID del host (`CAMBRIDGE_UID` /
> `CAMBRIDGE_GID`), así que no deja archivos propiedad de `root`.

## Despliegue desde tu equipo

```bash
./deploy.sh
```

El script:

1. Comprueba SSH y que el host remoto tiene Docker + Compose v2.
2. Sincroniza el código con `rsync` a `~/cambridge`, excluyendo `.env`,
   `database/`, `storage/`, audio subido y `node_modules`.
3. Copia `data/vocabulary` aparte, sin `--delete`: es la lista de palabras que
   aportas tú (está en `.gitignore`), y un checkout sin ella no debe borrar la
   copia del host.
4. Crea `storage/{database,audio,uploads,models}` si no existen.
5. Si el remoto no tiene `.env`, lo crea desde `.env.docker.example`.
   Ese archivo se conserva entre despliegues y nunca se sube al repositorio.
6. Detecta el UID/GID del usuario remoto y construye el backend con ese
   usuario, para que los archivos de `storage/` no queden propiedad de `root`.
7. Hace una copia online de SQLite en `storage/database/backups/`
   (conserva las 10 últimas).
8. Construye las imágenes.
9. Para el backend y aplica las migraciones pendientes con
   `scripts/migrate_database.py`. La app crea tablas que faltan con
   `create_all`, pero no puede añadir columnas a tablas existentes: los cambios
   de esquema viven en Alembic. El script es idempotente y reconoce una base
   creada por la app sin revisión de Alembic (la marca y la actualiza).
10. Levanta los contenedores y espera al healthcheck.
11. Importa `data/vocabulary/evp-british.csv` si la tabla de vocabulario está
   vacía y muestra cuántas palabras activas quedan.

Si la migración falla, el script se detiene antes de arrancar: el backup del
paso 7 está en `storage/database/backups/` y la versión anterior sigue
instalada.

Variables útiles:

```bash
HTTP_PORT=9000 ./deploy.sh
DEPLOY_TARGET=otro@192.168.1.20 REMOTE_DIR=/srv/cambridge ./deploy.sh
VOCAB_IMPORT=always ./deploy.sh     # reimporta la lista aunque haya palabras
VOCAB_IMPORT=never ./deploy.sh      # no toca la tabla de vocabulario
```

## Vocabulario

La lista EVP es contenido, no estado: viaja con el despliegue y se importa en la
base de datos. Sin ella, la pantalla de repaso de palabras de un despliegue
nuevo queda vacía.

Por defecto (`VOCAB_IMPORT=auto`) la importación solo ocurre si
`vocabulary_entries` está vacía. Es deliberado: el importador es idempotente,
pero reimportar el CSV sustituye la definición guardada de cada palabra por la
del archivo (la lista EVP no trae definiciones), borrando las que la app generó.

Si cambias de lista, usa `VOCAB_IMPORT=always`, o desde el host:

```bash
docker compose exec backend python /app/scripts/import_wordlist.py \
  --file /app/data/vocabulary/evp-british.csv \
  --source "EVP Online" --source-ref "https://englishprofile.org" --replace
```

`--replace` borra las palabras y el progreso asociado; el despliegue guarda
antes una copia de la base de datos.

## Qué persiste

| Ruta en el host | Contenido |
| --- | --- |
| `storage/database/` | SQLite, secreto de sesión y backups |
| `storage/audio/` | Grabaciones de listening subidas |
| `storage/uploads/` | Grabaciones de speaking |
| `storage/models/` | Pesos de faster-whisper |

`data/vocabulary/` no es un volumen: es contenido versionable que el despliegue
copia y la imagen incluye. Si lo editas en el host, vuelve a desplegar para
reconstruir la imagen.

Los volúmenes son bind mounts: puedes copiarlos, inspeccionarlos o restaurarlos
sin usar Docker. Un despliegue nunca los sobrescribe.

## Configuración

Edita `.env` en el host remoto y vuelve a desplegar. Lo más habitual:

```ini
CAMBRIDGE_HTTP_PORT=8081
CAMBRIDGE_LLM_PROVIDER=deepseek-v4-pro
CAMBRIDGE_LLM_MODEL=deepseek-v4-pro
CAMBRIDGE_LLM_API_KEY=sk-...
```

La primera transcripción descarga el modelo de Whisper (`base` por defecto)
en `storage/models/`; las siguientes lo reutilizan.

## Operación

```bash
docker compose logs -f
docker compose ps
docker compose restart backend
docker compose down          # para; los bind mounts siguen en disco
```

Para actualizar solo el frontend o el backend, `docker compose up -d --build`
reconstruye ambos; Docker reutiliza las capas que no cambiaron.

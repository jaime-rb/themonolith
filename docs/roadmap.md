# Roadmap de la AI Factory

Estado del trabajo y qué queda por hacer, para retomarlo sin releer todo el
historial. Última actualización: 2026-11-26.

Alcance de esta entrega: **Foundation v0.1.0**, la base ejecutable. Lo que sigue
son las fases que quedaron fuera a propósito, con criterio de aceptación y los
archivos donde se tocan.

---

## 1. Dónde estamos

### Lo que ya funciona y está verificado

| Pieza | Estado | Dónde |
| --- | --- | --- |
| Monorepo con la fábrica en la raíz y Cambridge anidado | hecho | `factory/`, `projects/cambridge/` |
| Cinco esquemas JSON (project, agent, workflow, memory, deploy) | hecho | `schemas/` |
| Plantilla `fullstack` versionada (1.0.0) | hecho | `project-templates/fullstack/` |
| Provisioner con renderizado en directorio temporal y registro atómico | hecho | `factory/provisioner/` |
| CLI `factory create \| list \| deploy \| validate` | hecho | `factory/provisioner/cli.py` |
| Registry atómico como índice, con detección de drift | hecho | `factory/core/registry.py` |
| Brain en filesystem con aislamiento por proyecto | hecho | `factory/brain/providers/filesystem.py` |
| Contrato de agentes + adaptador mock | hecho | `factory/agents/` |
| Motor de workflows secuencial con orden topológico | hecho | `factory/workflows/engine.py` |
| Despliegue declarativo por proyecto | hecho | `factory/deploy.py`, `.factory/deploy.yaml` |
| Scripts de validación y de tests | hecho | `scripts/validate.sh`, `scripts/test.sh` |
| Cambridge movido con historial intacto | hecho | `git log --follow` funciona |

### Verificación actual (debe seguir en verde)

```bash
./scripts/validate.sh    # 10/10 checks
./scripts/test.sh        # 66 tests de plataforma + 496 de Cambridge
```

Números de referencia: **66** tests de la plataforma, **496** del proyecto.

### Lo que NO está hecho

Nada de lo que sigue es ficción: cada punto indica qué falta exactamente y cómo
saber que está terminado.

---

## 2. Fase siguiente: runtime real de agentes

**Por qué primero.** Hoy el único adaptador es `mock`. Todo lo demás (workflows,
Brain, manifiestos) ya está probado contra él, así que conectar un runtime real
es el cambio que convierte la fábrica en algo que produce trabajo.

**Qué falta**

1. Un adaptador que implemente `AgentAdapter` (`execute`, `health_check`) contra
   un framework concreto. Empezar por uno solo, no por dos.
2. Registrarlo en `factory/agents/runtime.py` (`_ADAPTERS`).
3. Resolver la configuración de modelo por agente: el esquema ya admite
   `model.provider` y `model.model_id`, pero nadie los lee todavía.
4. Pasar del prompt al `AgentTask`: decidir qué entra en `instruction` y qué en
   `context` (hoy el motor sólo pone `context.outputs`).

**Archivos**: `factory/agents/adapters/<nombre>.py`, `factory/agents/runtime.py`,
posiblemente `factory/agents/contracts.py` si aparece un campo que todos los
adaptadores necesiten.

**Criterio de aceptación**: un workflow de `project-templates/fullstack/workflows/`
se ejecuta de principio a fin con el adaptador real y produce artefactos en el
proyecto. El test equivalente con `mock` sigue pasando sin cambios.

**Decisión pendiente**: el framework. Está abierta a propósito en la
especificación; no cerrarla antes de tener un workflow real que ejecutar.

---

## 3. Motor de workflows: lo que el contrato ya permite y el motor no

El contrato (`factory/workflows/contracts.py`) ya lleva el grafo, así que estas
mejoras no cambian ningún manifiesto:

| Falta | Notas |
| --- | --- |
| Reintentos por paso | `AgentResult` ya distingue fallo de excepción, que es lo que hace posible reintentar sin capturar errores ajenos. |
| Ejecución en paralelo de pasos independientes | `topological_order` devuelve un orden válido; para paralelizar hace falta agrupar por nivel. |
| Puertas de aprobación | `WorkflowCompletion` tiene `require_review_approval` y `require_tests_passed`, pero el motor los **ignora**. Hoy son decorativos. |
| Persistencia de ejecuciones | `WorkflowRun` vive sólo en memoria. |

**Criterio de aceptación**: un workflow con un paso que falla una vez y luego
funciona termina en `ok` con `attempts: 2`, y uno con `require_review_approval`
no termina hasta que la revisión devuelve aprobación.

---

## 4. Memoria operativa en PostgreSQL + pgvector

Hoy sólo hay scaffolding, y es deliberado: nada obliga a levantar una base de
datos para usar la fábrica.

**Qué falta**

1. Implementar `PostgresBrainProvider` (`factory/brain/providers/postgres.py`
   hoy lanza `NotImplementedError` a propósito).
2. Migraciones reales en `infrastructure/postgres/migrations/` (vacío).
3. Búsqueda semántica **con filtros obligatorios por `scope` y `project_id`
   aplicados antes del ranking**, nunca después.
4. Conectar `factory/brain/access.py` para elegir proveedor por configuración
   (`memory.knowledge_provider`), que hoy rechaza cualquier valor distinto de
   `filesystem`.

**Criterio de aceptación**: los tests de aislamiento de `tests/unit/test_brain.py`
pasan también contra el proveedor Postgres, sin cambios en los tests.

**Riesgo a vigilar**: es fácil que el proveedor semántico devuelva algo de otro
proyecto y que un test no lo note. El test de aislamiento debe correr contra
ambos proveedores, no sólo contra filesystem.

---

## 5. Promoción de conocimiento proyecto → fábrica

El flujo está diseñado pero no implementado. Hoy:
- `propose()` escribe en `proposals/`, que la búsqueda no lee. ✅
- `governance.require_learning_approval: true` existe en `factory.yaml`. ✅
- **No hay comando que apruebe**, ni registro de quién aprobó qué.

**Qué falta**: `factory knowledge approve <entry>` (o equivalente) que mueva un
archivo de `proposals/` a su sección, compruebe el flag de gobernanza y deje
constancia en `factory-brain/governance/`.

**Criterio de aceptación**: una propuesta no aparece en `search()` hasta que se
aprueba, y la aprobación queda registrada con fecha y origen.

---

## 6. Migraciones de plantilla

Los templates tienen versión y cada proyecto registra la suya, pero **no hay
mecanismo de migración**. Es lo que permite que un proyecto evolucione sin
recrearse.

**Qué falta**: comparar `template.version` del manifiesto con la de la plantilla
actual y aplicar los cambios declarados. Sin esto, "actualizar el proyecto a la
nueva plantilla" no tiene punto de partida.

**Criterio de aceptación**: un proyecto creado con `1.0.0` se actualiza a una
`1.1.0` que añade una carpeta, conservando su brain, sus decisiones y su código.

---

## 7. Despliegue: lo que falta para darlo por cerrado

`factory deploy` está probado **sólo con `--dry-run`**. Nunca se ha ejecutado el
despliegue real a través de la fábrica.

| Falta | Notas |
| --- | --- |
| Ejecutar `factory deploy --id cambridge` de verdad | Debe comportarse igual que `./deploy.sh` desde `projects/cambridge/`. |
| Cubrir en tests la ruta de ejecución del mecanismo | `plan_deployment` está probado; `deploy_project` con ejecución real no. |
| `docker-compose` como mecanismo | Declarado en el esquema y en `factory/deploy.py`, sin probar. |
| `post_deploy` (`migrate-database`, `vocabulary-import`) | El manifiesto los declara; `deploy.sh` los hace por su cuenta. La fábrica no los interpreta. |

**Criterio de aceptación**: `factory deploy --id cambridge` desde la raíz termina
con la app respondiendo en `http://192.168.1.151:8081/api/health`, sin invocar el
script a mano.

**Estado del host** (comprobado el 2026-11-26): el Pi sirve el bundle
`index-Brs8Ud6V.js`, el mismo que el build local, así que está al día con el
trabajo de Cambridge. No hay despliegue pendiente; lo que falta es hacerlo **a
través de la fábrica** en lugar de con el script directo.

---

## 8. Observabilidad y CI

Nada de esto existe aún, y no hace falta para que la fábrica funcione.

- **CI**: no hay `.github/workflows/`. Un pipeline mínimo sería
  `scripts/validate.sh` + `scripts/test.sh` en cada push.
- **Observabilidad** (`infrastructure/observability/` vacío): trazas de workflow
  e historial de ejecuciones empiezan a tener sentido cuando el runtime sea real.
- **Catálogo de agentes** (`factory-brain/agent-catalog/`): los agentes se
  definen en `agents/team.yaml` de cada proyecto. El catálogo compartido está
  vacío; hoy nadie lo consulta.

---

## 9. Decisiones ya tomadas (no reabrir sin motivo)

Estas se discutieron y se resolvieron; el motivo está al lado para que se pueda
evaluar si sigue vigente.

| Decisión | Motivo |
| --- | --- |
| `project.yaml` **plano**, `deploy.yaml` **envuelto** en `deploy:` | El esquema de proyecto describe la entidad; el de deploy describe un documento. Un criterio por archivo, sin esquemas casi-duplicados. |
| El esquema de proyecto **no admite `technology`** | `additionalProperties: false`. Las decisiones tecnológicas viven en `template.yaml`. |
| `TRUE_FALSE` sí está entre los formatos de lección de Cambridge | Sin él, todos los bloques noruegos quedaban con un solo formato y el selector se ocultaba. |
| Aislamiento del Brain **se rechaza**, no se degrada | Un read de proyecto sin `project_id` lanza error; nunca cae a una carpeta compartida. |
| `git mv` para anidar Cambridge | Conserva el historial por archivo (60 commits). |
| Venvs no se mueven | No son relocalizables. `.venv` raíz = fábrica; `projects/cambridge/.venv` = proyecto. |
| `deploy.sh` lee el manifiesto con `awk` | Debe funcionar con sólo bash/ssh/rsync, sin PyYAML en el host. |
| Registrar Cambridge como `template: fullstack` + `status: active` | Es el template más cercano; no fue generado por él. |

---

## 10. Trampas conocidas del entorno

Cosas que costaron tiempo y que conviene recordar:

1. **Las herramientas de edición pueden reportar éxito sin escribir en disco.**
   Verificar siempre con `grep` después de un lote de cambios. Si no llegó,
   parchear con un script que **compruebe el número de coincidencias** antes de
   escribir.
2. **`tests/fixtures/factory.py` ensombrece el paquete `factory`.** Por eso el
   módulo se llama `factory_fixtures.py` y se importa por nombre.
3. **Vite muere con `ENOSPC`** si no se usa `CAMBRIDGE_VITE_POLLING=1`.
4. **El shell del agente elimina un `cd &&` inicial**; usar rutas absolutas o
   `npm --prefix`.
5. **Copias obsoletas en rutas antiguas**: tras mover archivos, alguna herramienta
   puede recrearlos en la ruta vieja. Comprobar con `git status` que no aparece un
   `backend/` suelto en la raíz.
6. **El Pi está muy cargado** (`load average` > 8 con 4 núcleos por otro servicio):
   los despliegues tardan varios minutos y el contenedor de frontend tarda en
   aceptar conexiones. No interpretar un `000` inmediato como fallo.

---

## 11. Cómo retomar

Orden recomendado, de menor a mayor incertidumbre:

1. `./scripts/validate.sh && ./scripts/test.sh` — confirmar que la base sigue sana.
2. Elegir **un** adaptador real (§2) y conectarlo. Sin esto, el resto son mejoras
   sobre algo que aún no produce trabajo.
3. Puertas de aprobación del motor (§3), que son baratas y hoy son decorativas.
4. Despliegue real por la fábrica (§7), incluido el despliegue pendiente de
   Cambridge.
5. PostgreSQL + búsqueda semántica (§4) y promoción de conocimiento (§5), que van
   juntos: sin aprobación, la memoria compartida no debería crecer.
6. Migraciones de plantilla (§6) cuando haya un segundo proyecto de verdad.

Al empezar, revisar `factory-brain/foundation/` antes de tocar los contratos: ahí
está el porqué de las reglas de aislamiento y de aprobación.

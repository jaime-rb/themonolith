# Plan de desarrollo — Cambridge English Trainer

**Versión:** 1.1\
**Fecha:** noviembre de 2026\
**Cambios en 1.1:** se añaden el módulo de estadísticas y evolución
(§20) y la selección de usuario con registro simple sin contraseña (§21).
Ambas partes se integran en las fases (§13), en la priorización (§14), en el
modelo de datos (§8) y en la API (§5).

**Objetivo:** diseñar y desarrollar una aplicación web de entrenamiento de
inglés y preparación de exámenes Cambridge para los niveles A2, B1, B2, C1 y C2.

------------------------------------------------------------------------

## 1. Visión del producto

Cambridge English Trainer será una plataforma de aprendizaje personalizada que
permitirá:

- Practicar gramática y vocabulario por nivel y tema.
- Realizar ejercicios con formatos inspirados en los exámenes Cambridge.
- Generar ejercicios nuevos mediante un modelo de lenguaje (LLM).
- Importar y trabajar con materiales propios cuando se disponga de los derechos
  necesarios.
- Corregir respuestas y explicar los errores.
- Registrar el historial de intentos y detectar patrones de dificultad.
- Programar repasos mediante repetición espaciada.
- Practicar las cuatro destrezas: Reading, Use of English, Writing, Listening y
  Speaking, según el examen correspondiente.
- Realizar simulacros cronometrados y consultar la evolución.

La aplicación no debe limitarse a generar preguntas. Su principal valor será
convertir los resultados de cada sesión en un plan de aprendizaje adaptativo.

### Principios de producto

1. **Aprendizaje basado en datos:** cada respuesta aporta información sobre el
   dominio de un contenido.
2. **Trazabilidad:** todo ejercicio debe estar vinculado a uno o varios
   objetivos de aprendizaje.
3. **Corrección fiable:** las respuestas objetivas se corrigen mediante reglas
   deterministas siempre que sea posible; el LLM explica y evalúa tareas
   abiertas.
4. **Adaptabilidad:** la dificultad y la selección de ejercicios se ajustan al
   rendimiento.
5. **Fidelidad al examen:** cada examen tiene su propia estructura, tiempos,
   instrucciones y criterios.
6. **Separación de contenidos y progreso:** el catálogo académico es
   independiente de los resultados de cada estudiante.
7. **Identidad ligera, datos aislados:** cada perfil es independiente y sus
   datos nunca se mezclan, aunque el acceso no use contraseña.

------------------------------------------------------------------------

## 2. Alcance y niveles

### Niveles previstos

| Nivel | Examen Cambridge asociado | Código interno |
| --- | --- | --- |
| A2 | A2 Key | `A2` |
| B1 | B1 Preliminary | `B1` |
| B2 | B2 First | `B2` |
| C1 | C1 Advanced | `C1` |
| C2 | C2 Proficiency | `C2` |

El producto distinguirá dos conceptos:

- **Nivel de práctica:** nivel lingüístico de los ejercicios.
- **Objetivo de preparación:** examen concreto que se desea preparar.

Así, una persona podrá practicar gramática B2 aunque su objetivo sea presentarse
al C1.

Los formatos de examen, sus partes y sus criterios de evaluación se configurarán
por separado para cada certificación. No se asumirá que todos los exámenes
comparten la misma estructura.

------------------------------------------------------------------------

## 3. Usuarios y modos de uso

### Modos principales

1. **Entrenamiento adaptativo:** la aplicación selecciona ejercicios según el
   historial y los puntos débiles.
2. **Entrenamiento por tema:** el usuario elige un contenido concreto, por
   ejemplo, `REPORTING_VERBS`.
3. **Práctica por formato de examen:** el usuario selecciona una parte concreta
   del examen.
4. **Simulacro:** sesión cronometrada con condiciones similares a las del
   examen.
5. **Repaso de errores:** recuperación de preguntas y conceptos fallados
   anteriormente.
6. **Estudio general:** práctica de idioma sin preparar necesariamente un examen
   específico.
7. **Consulta de evolución:** análisis del rendimiento general y por tipo de
   ejercicio (§20).

### Perfiles

Cada perfil mantiene su propio historial, progreso, errores, repasos y
estadísticas. El acceso es local y sin contraseña (§21).

------------------------------------------------------------------------

## 4. Arquitectura funcional

La aplicación se dividirá en cuatro motores independientes, más un módulo de
analítica que los consume sin modificarlos.

### 4.1. Knowledge Engine

Gestiona el catálogo de conocimientos:

- Gramática.
- Vocabulario.
- Collocations.
- Phrasal verbs.
- Dependent prepositions.
- Word formation.
- Funciones comunicativas.
- Estrategias de examen.
- Subtemas, etiquetas, prerrequisitos y relaciones entre contenidos.

El catálogo será común en estructura, pero tendrá requisitos y profundidad
específicos por nivel.

### 4.2. Exercise Engine

Responsable de:

- Seleccionar plantillas de ejercicios.
- Generar preguntas con el LLM.
- Validar los ejercicios generados.
- Asociar ejercicios con contenidos del catálogo.
- Corregir respuestas objetivas.
- Solicitar al LLM explicaciones y evaluaciones de respuestas abiertas.

### 4.3. Learning Engine

Responsable de:

- Registrar intentos.
- Calcular indicadores de dominio.
- Detectar errores recurrentes.
- Programar repasos.
- Recomendar sesiones.
- Analizar la evolución por tema, habilidad y nivel.

### 4.4. Exam Engine

Gestiona:

- Estructura de cada examen.
- Partes y tipos de tareas.
- Duración y temporizadores.
- Instrucciones.
- Puntuaciones y criterios de evaluación.
- Simulacros y resultados.

### 4.5. Analytics Engine (nuevo en 1.1)

Responsable de:

- Agregar intentos por dimensión: nivel, destreza, tipo de ejercicio, parte,
  tema, dificultad y fecha.
- Calcular series temporales de evolución.
- Comparar periodos.
- Calcular retención y adherencia al repaso.
- Servir datos a la pantalla de estadísticas (§20).

No duplica la lógica del Learning Engine: lee los mismos intentos y reutiliza
las definiciones de dominio y precisión.

------------------------------------------------------------------------

## 5. Arquitectura técnica propuesta

| Capa | Tecnología propuesta | Responsabilidad |
| --- | --- | --- |
| Frontend | React + TypeScript | Interfaz, navegación y ejercicios |
| Estilos | CSS o Tailwind CSS | Diseño responsive |
| Backend | Python + FastAPI | API y lógica de negocio |
| Base de datos | SQLite inicialmente | Datos de usuario y aprendizaje |
| ORM / migraciones | SQLAlchemy + Alembic | Acceso y evolución del esquema |
| LLM | API de proveedor configurable | Generación, explicación y evaluación |
| Gráficas | Chart.js o Recharts | Estadísticas y evolución |
| Sesión de perfil | Cookie firmada + selección local | Identificar el perfil activo (§21) |
| Audio | Servicios de voz intercambiables | Listening y Speaking |
| Tests | Pytest + pruebas frontend | Calidad y regresiones |

### Evolución

- **MVP local:** frontend, FastAPI y SQLite ejecutados en el ordenador.
- **Versión multiusuario:** migración a PostgreSQL, autenticación real,
  despliegue y almacenamiento de archivos.
- **Costes de IA:** registrar consumo por operación, limitar llamadas y permitir
  modelos distintos según la tarea.

Las claves de API deben permanecer en el backend, nunca en el navegador ni en el
repositorio.

### API prevista para las nuevas partes

**Perfiles (§21)**

| Método | Ruta | Uso |
| --- | --- | --- |
| GET | `/api/profiles` | Lista de perfiles para la pantalla de selección |
| POST | `/api/profiles` | Crea un perfil con nombre visible |
| PATCH | `/api/profiles/{id}` | Renombra o cambia preferencias |
| DELETE | `/api/profiles/{id}` | Borra el perfil y sus datos, con confirmación |
| POST | `/api/profiles/{id}/select` | Activa el perfil y emite la cookie firmada |
| POST | `/api/profiles/clear` | Cierra la selección actual |
| GET | `/api/profiles/me` | Perfil activo y sus preferencias |

**Estadísticas (§20)**

| Método | Ruta | Uso |
| --- | --- | --- |
| GET | `/api/stats/overview` | Totales y KPIs del periodo |
| GET | `/api/stats/by-exercise-type` | Precisión, volumen y tendencia por tipo |
| GET | `/api/stats/evolution` | Serie temporal por métrica y granularidad |
| GET | `/api/stats/by-skill` | Rendimiento por destreza |
| GET | `/api/stats/by-topic` | Rendimiento y dominio por tema |
| GET | `/api/stats/errors` | Errores por categoría y tema |
| GET | `/api/stats/compare` | Comparación entre dos periodos |

Todos los endpoints aceptan `level`, `from`, `to` y filtros opcionales de
`exercise_type`, `skill` y `difficulty`. El perfil siempre se toma de la sesión,
nunca de un parámetro manipulable por el cliente.

------------------------------------------------------------------------

## 6. Organización del proyecto

```text
cambridge-english-trainer/
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── features/
│   │   │   ├── dashboard/
│   │   │   ├── exercises/
│   │   │   ├── writing/
│   │   │   ├── listening/
│   │   │   ├── speaking/
│   │   │   ├── mock-exams/
│   │   │   ├── progress/
│   │   │   ├── statistics/        # nuevo: estadísticas y evolución
│   │   │   └── profiles/          # nuevo: selección y gestión de perfiles
│   │   └── services/
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── engines/
│   │   │   ├── knowledge/
│   │   │   ├── exercise/
│   │   │   ├── learning/
│   │   │   ├── analytics/         # nuevo: agregación estadística
│   │   │   └── exam/
│   │   └── main.py
│   └── tests/
├── data/
│   ├── syllabus/
│   │   ├── levels/
│   │   │   ├── A2/
│   │   │   ├── B1/
│   │   │   ├── B2/
│   │   │   ├── C1/
│   │   │   └── C2/
│   │   └── shared/
│   ├── exercise_templates/
│   └── examples/
├── database/
├── docs/
├── scripts/
├── .env.example
├── .gitignore
└── README.md
```

------------------------------------------------------------------------

## 7. Diseño del catálogo de contenidos

### 7.1. Formato

Los catálogos se guardarán en JSON versionado. SQLite contendrá una copia
normalizada de los contenidos necesarios para consultas y relaciones.

Se evitará duplicar el mismo concepto en varios niveles cuando pueda
representarse como un concepto común con requisitos distintos por nivel.

### 7.2. Estructura conceptual

Cada contenido tendrá, como mínimo:

| Campo | Descripción |
| --- | --- |
| `id` | Identificador único, estable e inmutable |
| `name` | Nombre del contenido |
| `description` | Explicación del alcance |
| `category` | Categoría principal |
| `level_requirements` | Profundidad esperada por nivel |
| `subtopics` | Subcontenidos |
| `difficulty` | Dificultad orientativa |
| `exercise_types` | Formatos compatibles |
| `prerequisites` | Conocimientos previos |
| `tags` | Etiquetas para búsqueda y análisis |
| `examples` | Ejemplos de referencia |
| `version` | Versión del registro |

### 7.3. Ejemplo de concepto compartido

```json
{
  "id": "RELATIVE_CLAUSES",
  "name": "Relative Clauses",
  "category": "GRAMMAR",
  "level_requirements": {
    "B1": ["who", "which", "that", "where"],
    "B2": ["non_defining", "whose", "preposition_relative"],
    "C1": ["reduced_relatives", "advanced_relative_structures"],
    "C2": ["complex_formal_usage", "stylistic_precision"]
  },
  "tags": ["grammar", "clauses"]
}
```

Este ejemplo es ilustrativo: el catálogo definitivo deberá contrastarse con
fuentes pedagógicas y especificaciones oficiales. No se presentará como una
lista oficial cerrada de gramática Cambridge.

### 7.4. Catálogos por nivel

Cada nivel tendrá archivos específicos para:

- `grammar.json`
- `vocabulary.json`
- `exam_structure.json`
- `learning_objectives.json`

Los conceptos compartidos podrán residir en `shared/`, con referencias desde los
archivos de nivel.

------------------------------------------------------------------------

## 8. Modelo de datos

Tablas principales previstas para SQLite:

| Tabla | Propósito |
| --- | --- |
| `users` | Perfiles locales, preferencias y estado (sin contraseña) |
| `levels` | Niveles disponibles |
| `exam_types` | Exámenes y versiones de estructura |
| `topics` | Contenidos del catálogo |
| `topic_relations` | Prerrequisitos y relaciones |
| `exercises` | Enunciados y metadatos |
| `exercise_items` | Preguntas individuales |
| `answer_keys` | Soluciones y alternativas aceptadas |
| `attempts` | Respuestas de cada intento |
| `errors` | Errores clasificados |
| `topic_progress` | Dominio estimado por contenido |
| `review_schedule` | Próximos repasos |
| `study_sessions` | Sesiones de práctica |
| `writing_submissions` | Redacciones entregadas |
| `speaking_submissions` | Grabaciones y transcripciones |
| `mock_exams` | Simulacros realizados |
| `ai_evaluations` | Evaluaciones y explicaciones generadas |
| `progress_snapshots` | Agregados diarios por perfil para gráficas (§20) |

### Reglas importantes

- Cada ejercicio tendrá un identificador único.
- Un ejercicio podrá evaluar varios contenidos.
- Cada intento será inmutable como registro histórico.
- Las correcciones guardarán la versión del criterio utilizado.
- Los identificadores de contenidos no cambiarán aunque cambie su nombre.
- El progreso se calculará a partir de intentos, no se actualizará manualmente
  sin trazabilidad.
- **Todo dato de aprendizaje estará asociado a un `user_id`.** Ninguna consulta
  puede devolver datos de otro perfil.

### Cambios en `users` para 1.1

| Campo | Tipo | Notas |
| --- | --- | --- |
| `id` | entero | Clave primaria |
| `username` | texto único | Identificador técnico; se deriva del nombre y se desambigua |
| `display_name` | texto | Nombre visible, editable |
| `avatar_color` | texto | Color elegido para distinguir perfiles en la selección |
| `preferred_level` | texto | Nivel de práctica por defecto |
| `target_exam` | texto | Examen objetivo |
| `created_at` | fecha | Auditoría |
| `last_active_at` | fecha | Se actualiza al seleccionar el perfil |
| `archived_at` | fecha nula | Baja lógica para conservar trazabilidad |

No se almacenan contraseñas, correos ni datos personales en esta fase.

### Cambios para estadísticas

| Tabla | Propósito |
| --- | --- |
| `progress_snapshots` | Un registro diario por perfil y nivel con intentos, aciertos, precisión, dominio medio y minutos |
| `study_sessions` | Se añaden `finished_at`, `duration_seconds`, `items_answered`, `items_correct` |
| `attempts` | Se añade `time_spent_ms` opcional por ítem |
| `errors` | Se añade `error_code` y `resolved_at` para analítica de reincidencia |

`progress_snapshots` es una caché reconstruible, no una fuente de verdad. Si se
borra, se regenera desde `attempts`.

------------------------------------------------------------------------

## 9. Generación y corrección mediante LLM

### 9.1. Flujo de generación

1. El usuario selecciona nivel, habilidad, parte y dificultad.
2. El Exercise Engine selecciona los objetivos de aprendizaje.
3. El backend construye el prompt con instrucciones y restricciones.
4. El LLM devuelve el ejercicio en un esquema estructurado.
5. El sistema valida formato, soluciones, dificultad y coherencia.
6. Si no supera la validación, se rechaza o se regenera.
7. El ejercicio se guarda antes de mostrarse al usuario.

### 9.2. Corrección

Se utilizará una estrategia híbrida:

**Corrección determinista**

- Multiple choice.
- Open cloze con respuestas aceptadas.
- Word formation.
- Key word transformations con soluciones y variantes previamente validadas.

**Evaluación mediante LLM**

- Writing.
- Speaking.
- Respuestas abiertas cuando no sea viable una comparación exacta.

En las tareas abiertas, la evaluación debe incluir evidencias del texto o
transcripción que justifiquen la valoración.

### 9.3. Validación de ejercicios generados

Comprobar:

- Que el enunciado sea natural.
- Que exista una respuesta válida.
- Que las alternativas no introduzcan ambigüedades.
- Que la solución coincida con la explicación.
- Que el nivel sea adecuado.
- Que las instrucciones correspondan al formato seleccionado.
- Que no existan errores gramaticales en el propio ejercicio.

Se mantendrá un conjunto de ejercicios de referencia revisados manualmente para
evaluar la calidad de la generación.

### 9.4. Registro de versiones

Guardar:

- Modelo utilizado.
- Versión del prompt.
- Fecha de generación.
- Versión del validador.
- Resultado de la validación.

Esto permitirá investigar y corregir errores sistemáticos. El tipo de ejercicio
y la dificultad registrados permiten además analizar el rendimiento por formato
en §20.

### 9.5. Proveedores implementados

| Proveedor | Estado | Notas |
| --- | --- | --- |
| `stub` | Implementado | Banco curado offline, sin clave ni red |
| `deepseek` | Implementado | API compatible con OpenAI; `deepseek-chat` y `deepseek-reasoner` |

El adaptador de DeepSeek vive en `backend/app/engines/exercise/llm/deepseek.py`
y se selecciona con `CAMBRIDGE_LLM_PROVIDER`. La clave se lee solo en el backend
(`CAMBRIDGE_LLM_API_KEY`). Las respuestas del modelo nunca se sirven sin pasar
por el validador determinista, y los errores del proveedor se devuelven como
`503` con un motivo explícito (`unauthorized`, `rate_limited`, `timeout`,
`network`, `invalid_json`, `http_error`), sin sustituirlos silenciosamente por
el banco curado. El uso de tokens y el motivo de finalización quedan en
`generation_meta`. Detalles en `docs/exercise-providers.md`.

------------------------------------------------------------------------

## 10. Sistema de seguimiento del aprendizaje

### 10.1. Indicadores

Por cada tema se registrará:

- Número de intentos.
- Respuestas correctas.
- Respuestas incorrectas.
- Fecha de último intento.
- Evolución reciente.
- Dificultad de los ejercicios.
- Errores repetidos.
- Próxima fecha de repaso.
- Estimación de dominio y nivel de confianza.

No se calculará el dominio únicamente con el porcentaje de aciertos: también se
tendrá en cuenta la dificultad, la cantidad de observaciones y la antigüedad de
los resultados.

### 10.2. Taxonomía de errores

Ejemplos de categorías:

- Grammar.
- Vocabulary.
- Collocations.
- Dependent prepositions.
- Phrasal verbs.
- Word formation.
- Spelling.
- Register.
- Coherence and cohesion.
- Task achievement.
- Pronunciation.
- Fluency.

Un error podrá tener una categoría general y una referencia a un contenido
concreto del catálogo.

### 10.3. Repetición espaciada

Los errores y contenidos pendientes se programarán para repasos futuros.

El intervalo dependerá de:

- Si la respuesta fue correcta.
- Cuántas veces se ha acertado consecutivamente.
- La dificultad de la pregunta.
- El tiempo transcurrido.
- La confianza de la evaluación.

### 10.4. Recomendaciones adaptativas

El Learning Engine propondrá sesiones que combinen:

- Temas débiles.
- Errores recientes.
- Contenidos que toca repasar.
- Práctica de temas ya dominados.
- Preparación específica del examen objetivo.

El usuario siempre podrá ignorar la recomendación y seleccionar otro
entrenamiento.

------------------------------------------------------------------------

## 11. Módulos de la aplicación

### Módulo 1. Dashboard

- Rendimiento global.
- Progreso por nivel.
- Progreso por habilidad.
- Temas más débiles.
- Errores pendientes de repaso.
- Actividad reciente.
- Recomendación de próxima sesión.

### Módulo 2. Grammar & Vocabulary

- Catálogo navegable por nivel.
- Búsqueda de temas.
- Explicaciones y ejemplos.
- Entrenamiento por tema y subtema.
- Evaluación de dominio.
- Relaciones entre contenidos.

### Módulo 3. Reading & Use of English

- Partes correspondientes a cada examen.
- Ejercicios generados.
- Ejercicios importados de materiales propios.
- Temporizadores opcionales.
- Corrección y explicación.
- Registro de errores.

### Módulo 4. Writing

- Editor de texto.
- Selección de tipo de tarea.
- Instrucciones y límite de palabras.
- Temporizador opcional.
- Evaluación de Content, Communicative Achievement, Organisation y Language
  cuando corresponda.
- Correcciones contextualizadas.
- Comparación entre versiones.
- Historial de redacciones.

### Módulo 5. Listening

- Reproducción de audio.
- Preguntas asociadas.
- Controles de reproducción según el modo.
- Corrección.
- Transcripción posterior al intento.
- Análisis de distractores y fragmentos difíciles.

### Módulo 6. Speaking

- Preguntas y tareas por formato.
- Grabación de audio.
- Transcripción.
- Evaluación orientativa de fluidez, pronunciación, gramática y vocabulario.
- Detección de pausas y repeticiones.
- Historial de intervenciones.

### Módulo 7. Mock Exams

- Estructura específica por examen.
- Temporizadores.
- Instrucciones.
- Condiciones de simulacro.
- Resultados por parte.
- Informe final.
- Comparación entre simulacros.

### Módulo 8. Error Bank

- Todos los errores históricos.
- Filtros por nivel, habilidad, tema y fecha.
- Explicación de cada error.
- Reintento individual.
- Sesiones de repaso.
- Detección de errores recurrentes.

### Módulo 9. Statistics & Evolution (nuevo en 1.1)

Se detalla en §20. Resumen:

- Resumen general del periodo.
- Rendimiento por tipo de ejercicio.
- Evolución temporal de precisión, volumen y dominio.
- Comparación entre periodos y niveles.
- Rendimiento por destreza, tema y dificultad.
- Retención y adherencia al repaso.
- Exportación de datos.

### Módulo 10. Profiles (nuevo en 1.1)

Se detalla en §21. Resumen:

- Pantalla de selección de perfil.
- Creación con nombre, sin contraseña.
- Cambio rápido de perfil desde la cabecera.
- Edición, archivo y borrado con confirmación.
- Aislamiento estricto de datos.

------------------------------------------------------------------------

## 12. Interfaz y experiencia de usuario

La interfaz tendrá navegación principal sencilla:

1. Dashboard.
2. Practice.
3. Grammar & Vocabulary.
4. Writing.
5. Listening.
6. Speaking.
7. Mock Exams.
8. Error Bank.
9. Progress.
10. Statistics (nuevo).
11. Settings.

Además, la cabecera incorpora un selector de perfil (nuevo).

### Principios de diseño

- Responsive, con prioridad inicial para ordenador.
- Interfaz limpia y sin distracciones.
- Ejercicios que reproduzcan fielmente la disposición necesaria.
- Temporizadores visibles cuando proceda.
- Correcciones fáciles de entender.
- Navegación rápida entre preguntas.
- Guardado automático de respuestas.
- Accesibilidad y navegación mediante teclado.
- Gráficas legibles sin depender únicamente del color.
- Cambio de periodo y granularidad sin recargar la página.

------------------------------------------------------------------------

## 13. Plan de desarrollo por fases

### Fase 0. Definición y diseño

**Objetivo:** cerrar el modelo de contenidos y la arquitectura antes de
desarrollar funcionalidades complejas.

Tareas:

- [x] Definir requisitos funcionales.
- [x] Definir estructura de carpetas.
- [x] Diseñar el modelo de datos.
- [x] Definir identificadores y categorías.
- [x] Crear el esquema JSON del catálogo.
- [x] Diseñar los primeros prototipos de interfaz.
- [x] Elegir proveedor y modelo LLM (interfaz implementada y adaptador DeepSeek).
- [x] Definir criterios de calidad de ejercicios.
- [ ] Definir dimensiones y fórmulas de estadísticas (§20.2–20.4).
- [ ] Definir reglas de creación, cambio y borrado de perfiles (§21.3).

**Resultado:** especificación técnica y catálogo inicial.

### Fase 1. MVP de Reading & Use of English

**Objetivo:** tener un flujo completo y funcional de práctica.

Tareas:

- [x] Configurar frontend y backend.
- [x] Conectar SQLite.
- [x] Implementar importación del catálogo.
- [x] Crear dashboard inicial.
- [x] Implementar ejercicios de B1 y C1.
- [x] Implementar inicialmente Parts 1-4 de C1.
- [x] Crear generador de ejercicios.
- [x] Crear validador de ejercicios.
- [x] Implementar corrección determinista.
- [x] Guardar intentos.
- [x] Registrar errores.
- [x] Mostrar explicaciones.
- [x] Crear historial de actividad.
- [ ] Implementar Parts 5–8 con textos largos y matching.
- [x] Conectar un proveedor LLM real (DeepSeek, validado por las mismas reglas).
- [ ] Medir tiempo por ítem (`time_spent_ms`).

**Criterio de finalización:** poder generar, realizar, corregir y consultar
ejercicios, manteniendo el historial después de cerrar la aplicación.

### Fase 1.5. Perfiles locales y estadísticas básicas (nuevo en 1.1)

**Objetivo:** separar los datos por persona y ofrecer una primera lectura de la
evolución por tipo de ejercicio.

Tareas de perfiles:

- [x] Añadir `display_name`, `avatar_color`, `last_active_at` y `archived_at`.
- [x] Migrar el usuario local existente al primer perfil.
- [x] Crear endpoints de listado, creación, selección, edición y borrado.
- [x] Emitir cookie firmada con el perfil activo.
- [x] Sustituir el `user_id` fijo del backend por la sesión.
- [x] Añadir pantalla de selección y creación de perfil.
- [x] Añadir selector rápido en la cabecera.
- [x] Verificar aislamiento con pruebas de dos perfiles.

Tareas de estadísticas:

- [x] Crear el Analytics Engine y sus consultas de agregación.
- [x] Añadir `GET /api/stats/overview`.
- [x] Añadir `GET /api/stats/by-exercise-type`.
- [x] Añadir `GET /api/stats/evolution`.
- [x] Crear la pantalla Statistics con filtros de nivel y periodo.
- [x] Añadir gráficas de precisión y volumen por tipo.
- [x] Añadir comparación con el periodo anterior.
- [x] Añadir pruebas de cálculo y de aislamiento por perfil.

Extras entregados: `/stats/by-skill`, `/stats/by-topic`, `/stats/errors`,
`/stats/retention` y `/stats/compare`. Fórmulas en `docs/statistics.md`.
Pendiente de esta fase: `time_spent_ms` por ítem y `progress_snapshots` como
caché (no necesaria al volumen local actual).

**Criterio de finalización:** dos perfiles pueden alternarse sin compartir datos y
la pantalla Statistics muestra, para el perfil activo, precisión y volumen
generales y por tipo de ejercicio, con una serie temporal y comparación con el
periodo anterior.

**Estado:** completado salvo `time_spent_ms` y la caché de snapshots. Véanse
`docs/profiles.md` y `docs/statistics.md`.

### Fase 2. Catálogo multinivel y entrenamiento adaptativo

**Objetivo:** permitir que la plataforma funcione con distintos niveles.

Tareas:

- [x] Incorporar catálogos A2, B1, B2, C1 y C2 completos.
- [x] Crear requisitos por nivel.
- [x] Modelar conceptos compartidos.
- [x] Incorporar subtemas y prerrequisitos.
- [x] Crear selector de nivel y objetivo de examen.
- [x] Implementar dominio estimado por tema.
- [x] Implementar repetición espaciada.
- [x] Crear sesiones adaptativas de varios ejercicios.
- [x] Crear recomendaciones personalizadas.
- [x] Permitir entrenamiento libre por tema.
- [x] Persistir objetivos de aprendizaje y vincularlos a ejercicios.
- [ ] Implementar estadísticas completas (§20): destrezas, temas, dificultad,
      retención y exportación.

**Criterio de finalización:** el usuario puede cambiar de nivel sin cambiar de
aplicación ni perder su historial.

**Estado:** completado. 87 temas, 5 estructuras de examen, 50 objetivos
persistidos, sesiones adaptativas con plan almacenado y selector de nivel y
objetivo independientes. Las estadísticas de §20 están implementadas salvo la
exportación. Véase `docs/adaptive-sessions.md`.

### Fase 3. Writing

**Objetivo:** añadir evaluación de producción escrita.

Tareas:

- [x] Crear editor.
- [x] Incorporar tareas por examen.
- [x] Validar instrucciones y límites de palabras.
- [x] Evaluar según criterios específicos.
- [x] Mostrar comentarios por criterio.
- [x] Proponer mejoras y reescrituras.
- [x] Guardar versiones.
- [x] Detectar errores recurrentes.
- [x] Añadir estadísticas por criterio de Writing.

**Criterio de finalización:** el usuario puede entregar una redacción, recibir
una evaluación explicada y comparar sus textos a lo largo del tiempo.

**Estado:** completado. 15 tareas (3 por nivel), evaluación determinista por
criterios con evidencias citadas, versiones comparables, estadísticas por
criterio y detección de patrones recurrentes. La evaluación es orientativa y
basada en reglas; no sustituye a un examinador. Véase `docs/writing.md`.

### Fase 4. Listening y Speaking

**Objetivo:** incorporar práctica oral y auditiva.

Tareas:

- [x] Integrar reproducción de audio.
- [x] Incorporar ejercicios por examen.
- [x] Implementar transcripción.
- [x] Crear grabación de respuestas.
- [x] Evaluar Speaking.
- [ ] Analizar pronunciación y fluidez acústicamente.
- [x] Guardar transcripciones y resultados.
- [ ] Añadir historial de audio reproducible.
- [x] Añadir estadísticas de Listening y Speaking.

**Criterio de finalización:** poder completar tareas de Listening y Speaking y
revisar los resultados.

**Estado:** completado con dos límites explícitos. 10 tareas de Listening y 14
de Speaking; el audio de Listening se sintetiza en el navegador y el Speaking se
evalúa desde la transcripción, de modo que la pronunciación se devuelve como «no
evaluada» en lugar de inventar una banda. La fluidez se estima con ritmo y
muletillas, no con pausas reales. El historial de audio se limita a borrar
archivos y conservar transcripciones: no hay reproducción desde el servidor.
Véase `docs/listening-speaking.md`.

### Fase 5. Simulacros completos

**Objetivo:** reproducir la experiencia de un examen.

Tareas:

- [ ] Definir configuración de cada examen.
- [ ] Implementar temporizadores.
- [ ] Bloquear ayudas durante el simulacro.
- [ ] Guardar progreso parcial.
- [ ] Calcular resultados según las reglas aplicables.
- [ ] Generar informe final.
- [ ] Comparar resultados históricos.
- [ ] Añadir predicción orientativa de preparación.
- [ ] Añadir estadísticas de simulacros.

**Criterio de finalización:** completar simulacros de los exámenes soportados con
tiempos y formatos adecuados.

### Fase 6. Calidad y ampliación

- [ ] Mejorar generación y validación.
- [ ] Ampliar el banco de ejercicios.
- [ ] Añadir pruebas automatizadas.
- [ ] Optimizar consumo de LLM.
- [ ] Exportar e importar progreso y estadísticas (CSV/JSON).
- [ ] Exportar y borrar datos de un perfil.
- [ ] Mejorar experiencia móvil.
- [ ] Preparar autenticación real y despliegue multiusuario.
- [ ] Añadir nuevas certificaciones si procede.
- [ ] Medir métricas de producto y aprendizaje (§16).

------------------------------------------------------------------------

## 14. Priorización: qué construir primero

| Funcionalidad | Prioridad | Complejidad |
| --- | --- | --- |
| Catálogo JSON | Crítica | Media |
| Modelo de datos | Crítica | Media |
| Generador de ejercicios | Crítica | Alta |
| Validador de ejercicios | Crítica | Alta |
| Corrección objetiva | Crítica | Media |
| Historial de intentos | Crítica | Baja |
| Perfiles locales y selección de usuario (§21) | Crítica | Baja |
| Aislamiento de datos por perfil | Crítica | Media |
| Estadísticas generales (§20) | Alta | Media |
| Estadísticas por tipo de ejercicio (§20) | Alta | Media |
| Evolución temporal y comparación de periodos | Alta | Media |
| Error Bank | Alta | Media |
| Dashboard | Alta | Media |
| Entrenamiento adaptativo | Alta | Alta |
| Repetición espaciada | Alta | Media |
| Writing | Alta | Alta |
| Listening | Media | Alta |
| Speaking | Media | Alta |
| Simulacros completos | Media | Alta |
| Exportación de estadísticas | Media | Baja |

**Recomendación:** no empezar por Speaking, audio o simulacros. Primero hay que
demostrar que el ciclo generación → ejercicio → corrección → registro →
aprendizaje funciona correctamente.

**Orden recomendado para 1.1:** perfiles → aislamiento → estadísticas generales
→ estadísticas por tipo → evolución y comparación. Los perfiles van primero
porque todas las estadísticas deben calcularse por persona.

------------------------------------------------------------------------

## 15. Calidad, fiabilidad y protección de datos

### Calidad pedagógica

- Los ejercicios generados por IA no se considerarán correctos automáticamente.
- Se validarán soluciones y explicaciones.
- Se mantendrán ejemplos revisados manualmente.
- Se medirán errores de generación y corrección.
- Las puntuaciones de Writing y Speaking serán orientativas.
- No se afirmará que una predicción equivale a una nota oficial.

### Calidad de las estadísticas

- Toda métrica debe poder recalcularse desde `attempts`.
- Las definiciones deben ser estables y estar documentadas.
- Los periodos sin actividad se muestran como cero, no se interpolan.
- Las comparaciones indican el tamaño de la muestra.
- Con pocos intentos se muestra un aviso de baja confianza.
- No se comparan tipos de ejercicio con volúmenes muy distintos sin indicarlo.

### Materiales oficiales

- Utilizar materiales propios o con licencia adecuada.
- No redistribuir exámenes protegidos.
- Registrar la procedencia y los permisos de los materiales importados.
- Mantener separados los ejercicios originales generados por la aplicación y los
  documentos importados.

### Privacidad y seguridad

- Proteger las claves API.
- No enviar datos personales innecesarios al LLM.
- Permitir exportar y borrar los datos del usuario.
- Guardar audios solo cuando el usuario lo autorice.
- Evitar almacenar documentos completos si no es necesario.
- La selección de perfil sin contraseña es una comodidad local, no un control de
  seguridad: debe advertirse en la interfaz.
- La cookie de perfil será `HttpOnly`, `SameSite=Lax` y firmada en el backend.
- Borrar un perfil elimina o archiva en cascada sus intentos, errores, progreso,
  repasos y estadísticas.
- En despliegue multiusuario se sustituirá por autenticación real.

------------------------------------------------------------------------

## 16. Métricas de éxito

La aplicación deberá medir tanto el uso como el aprendizaje.

### Métricas de producto

- Ejercicios completados.
- Sesiones semanales.
- Tiempo de práctica.
- Porcentaje de sesiones terminadas.
- Coste de IA por sesión.
- Perfiles activos y frecuencia de cambio de perfil.

### Métricas de aprendizaje

- Evolución de aciertos por tema.
- Reducción de errores repetidos.
- Retención después de varios días.
- Evolución por habilidad.
- Evolución por tipo de ejercicio.
- Rendimiento en simulacros.
- Diferencia entre resultados iniciales y recientes.

La métrica principal no será el número de ejercicios generados, sino la mejora
demostrable del estudiante.

Estas métricas de producto y aprendizaje se calculan en el módulo de §20, pero
se distinguen de él: §20 describe **qué ve el estudiante**; esta sección
describe **qué evalúa el equipo del producto**.

------------------------------------------------------------------------

## 17. Decisiones pendientes

Antes de comenzar el desarrollo habrá que cerrar estas cuestiones:

- [ ] ¿Aplicación exclusivamente local o preparada para varios usuarios?
- [x] ¿Se utilizará React o una interfaz HTML/JavaScript más sencilla? → React.
- [x] ¿Los perfiles serán solo locales o también en servidor? → locales, sin contraseña.
- [x] ¿Se permitirá archivar perfiles además de borrarlos? → sí.
- [x] ¿Qué granularidad de evolución se ofrece por defecto: día, semana o mes? → automática.
- [x] ¿Qué proveedor LLM se utilizará inicialmente? → DeepSeek vía API
  compatible con OpenAI, con el banco curado como alternativa offline y
  validación determinista de todas las respuestas (`docs/exercise-providers.md`).
- [ ] ¿Qué materiales oficiales o licenciados estarán disponibles?
- [ ] ¿Qué niveles se implementarán primero?
- [ ] ¿Se permitirá importar PDFs desde la primera versión?
- [ ] ¿Qué datos se conservarán de las grabaciones de Speaking?
- [ ] ¿Se necesitará sincronización entre dispositivos?
- [ ] ¿Los perfiles serán solo locales o también en servidor?
- [ ] ¿Se permitirá archivar perfiles además de borrarlos?
- [ ] ¿Qué granularidad de evolución se ofrece por defecto: día, semana o mes?
- [ ] ¿Se exportarán estadísticas en CSV, JSON o ambos?

### Decisión inicial recomendada

Desarrollar primero una aplicación local para un único dispositivo, con varios
perfiles sin contraseña, React, FastAPI y SQLite. Implementar B1 y C1 como
niveles piloto, pero diseñar el modelo de datos para soportar desde el inicio
A2, B2 y C2.

------------------------------------------------------------------------

## 18. Primer sprint propuesto

El primer sprint debe producir una base funcional, no una aplicación
visualmente completa.

1. Crear el repositorio y la estructura del proyecto.
2. Configurar FastAPI y React.
3. Crear SQLite y las primeras migraciones.
4. Definir el esquema definitivo de los contenidos.
5. Crear un catálogo inicial de gramática B1 y C1.
6. Importar el catálogo en SQLite.
7. Implementar una pantalla para navegar por los temas.
8. Crear un primer ejercicio de Use of English.
9. Guardar una respuesta y su corrección.
10. Mostrar el historial del intento.

**Resultado esperado:** una primera versión en la que se pueda seleccionar un
tema, realizar un ejercicio, corregirlo y guardar el resultado.

**Estado:** completado. Véase `docs/sprint-01-acceptance.md`.

### Segundo sprint propuesto (nuevo en 1.1)

1. Añadir perfiles locales y migrar el usuario existente.
2. Sustituir el identificador fijo por la sesión de perfil.
3. Crear la pantalla de selección y creación de perfil.
4. Añadir el selector de perfil en la cabecera.
5. Implementar agregaciones generales por perfil.
6. Implementar agregaciones por tipo de ejercicio.
7. Crear la pantalla Statistics con filtros.
8. Añadir evolución temporal y comparación con el periodo anterior.
9. Probar el aislamiento entre perfiles.
10. Documentar las fórmulas y sus límites.

**Resultado esperado:** dos perfiles independientes y una lectura clara de la
evolución general y por tipo de ejercicio.

**Estado:** completado. 47 pruebas en el backend, incluida la de aislamiento
entre perfiles y la de cambio de perfil.

------------------------------------------------------------------------

## 19. Visión a largo plazo

La aplicación evolucionará hacia un entrenador personal de inglés capaz de:

- Conocer el nivel y los objetivos del estudiante.
- Identificar lagunas de conocimiento.
- Seleccionar qué practicar en cada sesión.
- Generar ejercicios variados y validados.
- Explicar los errores de manera pedagógica.
- Medir la retención a lo largo del tiempo.
- Evaluar las cuatro destrezas.
- Preparar simulacros específicos.
- Recomendar cuándo el estudiante está preparado para presentarse a un examen.

**Principio rector del proyecto:**

> No construir una aplicación que genere ejercicios sin límite, sino una
> aplicación que sepa qué necesita aprender cada estudiante, por qué lo necesita
> y cómo comprobar que realmente lo ha aprendido.

------------------------------------------------------------------------

## 20. Estadísticas y evolución (nuevo en 1.1)

### 20.1. Objetivo

Responder, para el perfil activo, a cuatro preguntas:

1. ¿Cuánto estoy practicando y cómo voy en conjunto?
2. ¿En qué tipo de ejercicio rindo peor y cuál mejora?
3. ¿Estoy mejorando respecto a mi propio pasado?
4. ¿Qué debería practicar después?

Las estadísticas no sustituyen al Error Bank ni a las recomendaciones: los
alimentan y los explican.

### 20.2. Dimensiones de análisis

| Dimensión | Valores | Fuente |
| --- | --- | --- |
| Perfil | `user_id` | Sesión de perfil |
| Nivel | A2, B1, B2, C1, C2 | `exercises.level_code` |
| Destreza | READING, USE_OF_ENGLISH, WRITING, LISTENING, SPEAKING | `exercises.skill` |
| Tipo de ejercicio | MULTIPLE_CHOICE, OPEN_CLOZE, WORD_FORMATION, KEY_WORD_TRANSFORMATION, GAPPED_TEXT, MATCHING | `exercises.exercise_type` |
| Parte del examen | 1–8 según examen | `exercises.part` |
| Tema | ID del catálogo | `attempts.topic_ids` |
| Categoría | Grammar, Vocabulary, etc. | `topics.category` |
| Dificultad | 1–5 | `exercises.difficulty` |
| Tiempo | Día, semana, mes | `attempts.created_at` |
| Error | Categoría y código | `errors` |

### 20.3. Métricas generales

| Métrica | Definición |
| --- | --- |
| Intentos | Número de respuestas registradas en el periodo |
| Ejercicios completados | Ejercicios con todos sus ítems respondidos |
| Precisión | Puntuación obtenida / puntuación máxima |
| Precisión simple | Aciertos / intentos |
| Sesiones | Sesiones iniciadas y finalizadas |
| Tasa de finalización | Sesiones finalizadas / iniciadas |
| Días activos | Días con al menos un intento |
| Racha | Días consecutivos con actividad |
| Tiempo de práctica | Suma de duración de sesiones y tiempo por ítem |
| Cobertura | Temas practicados / temas disponibles del nivel |
| Dominio medio | Media del dominio de los temas con actividad |

### 20.4. Métricas por tipo de ejercicio

Para cada tipo se mostrará:

- Intentos y ejercicios distintos.
- Precisión y precisión simple.
- Puntuación media por ítem.
- Precisión ajustada por dificultad.
- Precisión en los últimos 7 y 30 días.
- Variación frente al periodo anterior.
- Tendencia (mejora, estable, empeora) con pendiente y tamaño de muestra.
- Temas asociados con peor rendimiento dentro de ese tipo.
- Tiempo medio por ítem, cuando exista.
- Nivel de confianza según número de observaciones.

**Precisión ajustada por dificultad:**

```text
esperado   = suma(peso_dificultad) / suma(peso_maximo)
ajustada   = precisión_observada - esperado + precisión_global
```

Los pesos se normalizan por dificultad (1–5) para no penalizar al estudiante que
practica contenido más difícil. La fórmula debe documentarse en la interfaz.

### 20.5. Evolución temporal

Series por día, semana o mes, según granularidad:

- Precisión (con media móvil de 7 días).
- Volumen de intentos.
- Dominio medio por tema.
- Errores nuevos y errores resueltos.
- Repasos vencidos y completados.
- Tiempo de práctica.

Reglas:

- Periodos sin actividad se muestran como cero o como hueco, nunca interpolados.
- Cada punto indica su tamaño de muestra.
- Las series se cortan si el perfil no tiene datos.
- Zona horaria: se guarda en UTC y se agrupa con la zona del navegador.

### 20.6. Comparación de periodos

Comparación entre dos rangos (por ejemplo, últimos 30 días frente a los 30
anteriores):

- Diferencia absoluta y relativa de precisión.
- Diferencia de volumen.
- Variación por tipo de ejercicio y por destreza.
- Temas que mejoran y temas que empeoran.
- Aviso explícito si alguno de los periodos tiene menos de N intentos.

### 20.7. Retención y repaso

- Porcentaje de contenidos acertados tras 1, 3, 7 y 30 días.
- Tasa de lapsos por tema.
- Repasos vencidos frente a completados.
- Precisión en primera práctica frente a repaso.
- Efecto del repaso: mejora entre el intento previo y el de repaso.

### 20.8. Datos y rendimiento

- Agregación en SQL sobre `attempts` y `exercises`.
- `progress_snapshots` como caché diaria para periodos largos.
- Índices previstos: `(user_id, created_at)`, `(exercise_id)`, `(user_id, topic_id)`.
- Recalculo completo disponible desde Ajustes.
- Paginación y límites de rango para evitar consultas costosas.
- Objetivo: respuesta menor de 300 ms con 50 000 intentos locales.

### 20.9. Interfaz

Pantalla **Statistics** con:

1. **Resumen:** KPI del periodo y comparación con el anterior.
2. **Por tipo de ejercicio:** tabla y gráfico de barras con precisión, volumen y
   variación; ordenable.
3. **Evolución:** gráfico de líneas con métrica y granularidad seleccionables.
4. **Por destreza y tema:** ranking de mejores y peores.
5. **Retención y repaso:** embudo y tasa de lapsos.
6. **Exportación:** CSV o JSON del periodo filtrado.

Filtros persistentes en la URL: nivel, rango de fechas, tipo, destreza y
dificultad. Estado vacío claro cuando no hay datos y aviso de baja confianza
cuando la muestra es pequeña.

### 20.10. Pruebas

- Cálculo de precisión, precisión ajustada y tendencia con datos conocidos.
- Periodos vacíos y periodos parciales.
- Agrupación por día, semana y mes con cambios de horario.
- Aislamiento: el perfil A nunca ve datos del perfil B.
- Comparación de periodos con muestras insuficientes.
- Consistencia entre estadísticas en vivo y `progress_snapshots`.
- Rendimiento con un volumen sintético grande.

------------------------------------------------------------------------

## 21. Selección de usuario: registro simple sin contraseña (nuevo en 1.1)

### 21.1. Objetivo

Permitir que varias personas usen la misma instalación local sin compartir
historial, sin introducir contraseñas ni correo electrónico.

El modelo es el de **perfiles locales**: identificar, no autenticar.

### 21.2. Flujo

1. Al abrir la aplicación, si no hay perfil activo, se muestra la pantalla de
   selección.
2. La pantalla lista los perfiles existentes con nombre y color.
3. El usuario elige uno y entra.
4. Si no existe, crea uno indicando solo un nombre visible.
5. El backend genera un `username` único a partir del nombre.
6. El perfil elegido se guarda en una cookie firmada `HttpOnly`.
7. Todas las peticiones resuelven el `user_id` desde esa cookie.
8. Desde la cabecera se puede cambiar de perfil o cerrar la selección.

### 21.3. Reglas

- **Sin contraseña, sin correo, sin recuperación de cuenta.** Se advierte en la
  interfaz que cualquiera con acceso al dispositivo puede entrar en cualquier
  perfil.
- El nombre visible es obligatorio (2–40 caracteres).
- El `username` técnico es único, estable y no se muestra como identidad.
- Se permite renombrar el nombre visible sin cambiar el identificador.
- Se permite elegir o asignar un color de avatar.
- El perfil activo se actualiza en `last_active_at`.
- Borrar un perfil exige escribir su nombre o confirmación explícita y elimina
  en cascada intentos, errores, progreso, repasos y agregados.
- Alternativamente, archivar conserva los datos pero oculta el perfil.
- No se puede borrar el último perfil sin crear otro.
- No se pueden mezclar datos entre perfiles bajo ninguna circunstancia.

### 21.4. Sesión

- El backend emite una cookie firmada con `user_id` y una marca de tiempo.
- La cookie es `HttpOnly`, `SameSite=Lax` y `Secure` cuando se sirve por HTTPS.
- Caducidad configurable (por defecto, 180 días) y renovación al usar la app.
- El cliente nunca envía `user_id` en el cuerpo ni en la URL para operaciones de
  lectura o escritura.
- Cerrar la selección elimina la cookie, no los datos.

### 21.5. Impacto en el backend

- Se sustituye la constante de usuario local por una dependencia
  `get_current_user()`.
- Todos los endpoints de intentos, progreso, errores, sesiones, repasos y
  estadísticas pasan a depender de esa función.
- Las consultas añaden siempre `user_id` al filtro.
- Los tests cubren explícitamente el aislamiento entre dos perfiles.
- La migración crea el primer perfil a partir del usuario local existente y
  conserva sus datos.

### 21.6. Interfaz

- Pantalla de selección con tarjetas de perfil.
- Formulario de creación con nombre y color.
- Menú de perfil en la cabecera: cambiar, editar, archivar, borrar.
- Aviso visible: "Perfil local sin contraseña; cualquiera con acceso a este
  dispositivo puede usarlo".
- Estado vacío con llamada a la acción para crear el primer perfil.
- En Ajustes: gestión de perfiles y borrado de datos.

### 21.7. Pruebas

- Crear perfil, seleccionarlo y comprobar que la cookie se emite.
- Dos perfiles con historiales distintos no comparten intentos ni estadísticas.
- Cambiar de perfil cambia dashboard, progreso y estadísticas.
- Borrar perfil elimina sus datos y no afecta a otros.
- Renombrar no rompe referencias.
- Sin cookie, los endpoints protegidos responden 401 o redirigen.
- La migración conserva el historial del usuario local previo.

### 21.8. Límites y evolución

- No hay seguridad real: es una separación de datos, no autenticación.
- No hay sincronización entre dispositivos.
- En la versión multiusuario se sustituye por autenticación (correo, OAuth o
  enlace mágico) manteniendo el mismo `user_id` como clave de aislamiento.
- La interfaz y la API se diseñan para que ese cambio no afecte a las
  estadísticas ni al historial.

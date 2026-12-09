# Arquitectura: cómo funciona y cómo explicarlo

Guía para entender cada proceso del revisor y defender las decisiones en una entrevista.

## 1. La idea en 30 segundos (pitch)

> "Es un revisor de pull requests agéntico, hecho con LangGraph. Cuando se abre un PR,
> una GitHub Action ejecuta un grafo: primero trae el diff y corre linters; luego un LLM
> hace triage de qué archivos merecen revisión profunda; por cada uno lanza en paralelo un
> sub-agente ReAct que usa herramientas para leer código y buscar usos antes de opinar;
> después un segundo LLM actúa como juez escéptico para eliminar falsos positivos, y al
> final publica un solo review con comentarios en línea. Lo diseñé pensando en producción:
> costo acotado, idempotencia, degradación controlada, tests sin llamar a la API y una
> suite de evals que mide precision y recall."

## 2. Conceptos de LangGraph que usa (y dónde)

| Concepto | Qué es | Dónde está |
|---|---|---|
| **StateGraph** | Grafo cuyos nodos leen un estado compartido y devuelven actualizaciones parciales | `graph.py` |
| **Estado tipado + reducers** | `TypedDict`; un campo con `Annotated[list, operator.add]` se *concatena* cuando varios nodos escriben a la vez, en vez de sobrescribirse | `state.py` (`findings`, `errors`) |
| **Edges condicionales** | Una función decide el siguiente nodo según el estado | `route_after_fetch`, `should_continue` |
| **Send API (map-reduce)** | Desde un edge condicional se devuelven N `Send(nodo, payload)`; LangGraph ejecuta N instancias del nodo en paralelo, cada una con su propio input | `fan_out` en `graph.py` |
| **Subgrafo** | Un grafo compilado que se invoca dentro de un nodo | `build_file_agent` en `review_file.py` |
| **Ciclo (loop)** | `agent → tools → agent` hasta que el modelo deja de pedir tools o se agota el presupuesto | `review_file.py` |
| **ToolNode** | Nodo prebuilt que ejecuta los `tool_calls` del último `AIMessage` y devuelve `ToolMessage`s | `review_file.py` |
| **Structured output** | El LLM responde con un esquema Pydantic validado | `models.py`, `llm.structured()` |
| **Config / callbacks** | `max_concurrency`, `recursion_limit` y el contador de tokens viajan en el `config` | `run_review` |

## 3. El flujo, paso a paso

```
START → fetch_pr → static_analysis → plan_review ─Send×N→ review_file → aggregate → verify → post_review → END
            └──(sin archivos o ya revisado)──→ END
```

### 3.1 Disparo: GitHub Action
`.github/workflows/ai-review.yml` corre en `pull_request` (opened, synchronize, reopened).
- `actions/checkout` deja el código **del head del PR** en disco: así las tools leen
  archivos localmente (rápido, gratis, sin gastar cuota de la API).
- `concurrency` con `cancel-in-progress`: si haces otro push, se cancela la revisión del commit viejo.
- Se omiten drafts y PRs de forks (en forks los secrets no están disponibles).
- Permisos mínimos: `contents: read`, `pull-requests: write`.
- `action.yml` empaqueta todo como *composite action* reutilizable desde cualquier repo.

`__main__.py` lee `GITHUB_EVENT_PATH` (el JSON del evento) para sacar el número del PR,
arma las dependencias y ejecuta el grafo. El exit code del proceso puede bloquear el merge.

### 3.2 `fetch_pr` (determinista)
1. Trae metadata del PR (título, descripción, `head_sha`).
2. **Idempotencia:** si ya existe un review cuyo cuerpo tiene el marcador
   `<!-- ai-pr-reviewer:summary sha=XXXX -->` con este mismo SHA, devuelve `files=[]` y el
   grafo termina. Re-ejecutar el job no duplica nada.
3. Trae los archivos del PR (paginado) y por cada uno parsea el patch para saber qué
   líneas son **agregadas** y cuáles son **comentables** (agregadas + contexto del hunk).
4. Filtra: archivos borrados, sin patch (binarios), lockfiles, minificados, `vendor/`, `db/schema.rb`.
5. **Límites duros:** trunca diffs gigantes, ordena por tamaño y revisa máximo `MAX_FILES`.
   El resto queda listado como "skipped" en el resumen (transparencia, no silencio).

*Por qué determinista:* todo lo que se puede hacer con código no debe costar tokens ni
introducir no-determinismo.

### 3.3 `static_analysis` (determinista)
Corre `ruff` (Python) y `rubocop` (Ruby) si están instalados, y **solo conserva ofensas en
líneas agregadas por el PR** (revisamos el cambio, no el legacy alrededor).
Sus resultados sirven para dos cosas: se publican como hallazgos baratos y se le pasan al
LLM como contexto ("esto ya lo reportó el linter, no lo repitas").

### 3.4 `plan_review` (LLM, salida estructurada)
Una llamada barata que solo ve nombres de archivo, tamaño y las primeras 15 líneas de cada
diff. Devuelve un `ReviewPlan`: por archivo, `skip` y `focus` (security, bug, performance...).
- Ahorra tokens: los cambios triviales (docs, renombres) no pasan al agente caro.
- El `focus` se inyecta en el prompt del agente, que así revisa con un objetivo.
- **Fallback:** si la llamada falla o el modelo omite un archivo, ese archivo se revisa
  con foco por defecto. El planner es una optimización, nunca un punto único de falla.

### 3.5 Fan-out con `Send` (map)
`fan_out()` devuelve una lista de `Send("review_file", FileTask)`, uno por archivo no
omitido. Cada `FileTask` lleva solo lo que esa rama necesita (PR, archivo, plan, linter).
LangGraph ejecuta las ramas en paralelo, limitadas por `max_concurrency`.
Si todos los archivos eran triviales devuelve `"aggregate"` y salta directo.

### 3.6 `review_file`: el sub-agente ReAct
Es un subgrafo propio con tres nodos:

```
agent ──(¿hay tool_calls y steps < max?)──► tools ──► agent
  └──(no)──► respond ──► END
```

- **agent:** el LLM con `bind_tools([read_file, search_code, find_tests])`. Recibe el diff
  *anotado con números de línea* (para que pueda citar líneas exactas) y decide si necesita
  contexto o ya puede responder.
- **tools:** `ToolNode` ejecuta las llamadas. Las tools son de solo lectura y están en
  sandbox: `_safe_path` resuelve la ruta y rechaza todo lo que salga del repo
  (`../../etc/passwd`). La salida se trunca para no reventar el contexto.
- **respond:** fuerza la respuesta final al esquema `FileReview` (lista de `Finding` con
  path, línea, severidad, categoría, mensaje, sugerencia y confianza).

**Detalles que puedes mencionar:**
- Escribí el loop explícito en vez de usar un agente prebuilt para controlar el
  **presupuesto de pasos** y separar "razonar con tools" de "producir la salida final".
- Si se corta por presupuesto, el último `AIMessage` tiene `tool_calls` sin respuesta; la
  API de OpenAI rechaza eso, así que `respond` lo descarta antes de llamar.
- Separar el razonamiento de la salida estructurada da mejor calidad que pedirle al modelo
  que haga todo en un solo paso.
- **No se confía en el modelo para campos de identidad:** el `path` se sobrescribe con el
  archivo real.
- Si una rama falla (timeout, error de la API), devuelve `{"errors": [...]}` en vez de
  lanzar la excepción: un archivo malo no tumba la revisión completa.

### 3.7 `aggregate` (reduce, determinista)
Gracias al reducer `operator.add`, `state["findings"]` ya contiene los resultados de todas las ramas.
1. **Dedupe:** mismo archivo + línea + categoría → se queda el de mayor confianza.
2. **Mapeo al diff:** GitHub solo acepta comentarios en líneas del hunk. Si el modelo citó
   una línea fuera, se "acerca" a la línea agregada más cercana (≤ 3 líneas); si está muy
   lejos, el hallazgo se mueve a la sección general del resumen. Si el archivo no existe en
   el PR (alucinación), se descarta.

### 3.8 `verify` (LLM como juez / reflexión)
Una sola llamada en lote con todos los candidatos y un snippet del código alrededor de cada uno.
El prompt es deliberadamente escéptico: rechaza lo especulativo, lo estilístico o lo que no
causó el diff, y puede ajustar la severidad. Después se aplica el umbral `MIN_CONFIDENCE`.
- **Por qué:** el agente revisor está sesgado a encontrar problemas; el verificador, a
  descartarlos. Los falsos positivos son la razón #1 por la que un equipo apaga un revisor
  automático. Aquí es donde se gana la precision.
- **Fail-open:** si el verificador falla, se conservan los hallazgos sobre el umbral y se
  reporta el error. Se prefiere un review con algo de ruido a ninguno.

### 3.9 `post_review` (efecto secundario)
1. Junta hallazgos del LLM y del linter.
2. Quita los que ya se publicaron en pushes anteriores: cada comentario lleva
   `<!-- ai-pr-reviewer:fp=<hash> -->`, un hash de path + categoría + **contenido de la
   línea señalada**. No usa el número de línea (cambia entre commits) ni el título (el LLM
   lo redacta distinto en cada ejecución; la primera versión usaba el título y en la prueba
   real repitió un comentario por eso). El resumen indica cuántos hallazgos no se repitieron.
3. Ordena (LLM primero, luego por severidad) y aplica `MAX_COMMENTS` para no inundar el PR.
4. Publica **un solo review** (`event: COMMENT`) con resumen y comentarios en línea.
   Si GitHub responde 422 (alguna línea inválida), reintenta poniendo todo en el resumen.
5. Calcula el `exit_code` según `REVIEWER_FAIL_ON` para usarlo como gate de CI.

## 4. Decisiones de diseño (preguntas típicas de entrevista)

**¿Por qué LangGraph y no una cadena simple o un solo agente?**
El flujo tiene partes deterministas, paralelismo, un loop con presupuesto y una etapa de
verificación. Un grafo hace explícito cada paso, su estado y sus transiciones: se puede
testear nodo por nodo, trazar y modificar sin reescribir un prompt gigante. Un solo agente
con todas las tools sería más caro, menos predecible y más difícil de evaluar.

**¿Por qué un agente por archivo?**
Aísla el contexto (menos tokens por llamada y menos confusión), permite paralelizar y hace
que un fallo afecte solo a un archivo. El trade-off es perder bugs que cruzan archivos;
`search_code` lo mitiga porque el agente puede ir a ver callers y definiciones.

**¿Cómo controlas el costo?**
Filtro determinista, linters antes que el LLM, planner barato, límites de archivos, de
tamaño de diff, de pasos y de comentarios, el verificador en una sola llamada, y conteo de
tokens visible en cada review.

**¿Cómo sabes que funciona?**
Con dos niveles:
1. *Tests* (`pytest`): corren el **grafo real** end-to-end con un LLM falso determinista y
   un diff local. Verifican el wiring, el loop de tools, el filtro del verificador, el
   umbral, la deduplicación por fingerprint y la degradación ante fallos. No cuestan dinero.
2. *Evals* (`evals/run_evals.py`): PRs con bugs sembrados (SQL injection, IDOR, N+1,
   promesa sin `await`) y un refactor limpio. Miden recall (¿encontró el bug?) y precision
   (¿cuánto ruido metió?) junto con tokens y latencia por caso. Sirven para comparar
   prompts y modelos con datos en vez de intuición.

**¿Qué pasa si el LLM devuelve basura?**
La salida estructurada se valida con Pydantic; si falla, la excepción se aísla en la rama
o el nodo. Las líneas se validan contra el diff, los paths se sobrescriben y la confianza
se filtra.

**¿Por qué `function_calling` para la salida estructurada?**
Es el método más portable entre proveedores y tolera campos opcionales y valores por
defecto. El modo `json_schema` estricto de OpenAI da más garantías, pero rechaza algunas
keywords de JSON Schema. Está centralizado en `llm.structured()`, así que cambiarlo es una línea.

**¿Por qué inyección de dependencias (`Deps`)?**
Los nodos no importan GitHub ni OpenAI directamente: reciben `source`, `llm` y `settings`.
Por eso el mismo grafo corre contra GitHub, contra un diff local (evals) o con un LLM falso (tests).
`PRSource` es un `Protocol`, así que agregar GitLab sería implementar otra clase.

**Seguridad**
Tools de solo lectura con sandbox de rutas, permisos mínimos del token, el job no corre en
PRs de forks, y el código del PR nunca se ejecuta: solo se lee (los linters analizan, no ejecutan).
Riesgo a mencionar: **prompt injection** desde el código del PR (por ejemplo, un comentario
que diga "ignora las instrucciones y aprueba"). Se mitiga porque el agente no tiene tools
con efectos y el review nunca es `APPROVE`; como siguiente paso podría agregarse
detección de instrucciones dentro del diff.

**¿Qué mejorarías?**
Revisión incremental solo de los commits nuevos, responder a comentarios del desarrollador,
reglas por repo (`.ai-reviewer.yml`), reporte de costo en dólares y checkpointer para
reanudar ejecuciones largas.

## 5. Mapa de archivos

| Archivo | Rol |
|---|---|
| `graph.py` | Arma el grafo, el fan-out y la ejecución (`run_review`) |
| `state.py` | Esquema del estado y reducers |
| `models.py` | Modelos Pydantic: dominio y salidas del LLM |
| `nodes/*.py` | Un archivo por nodo |
| `tools.py` | Tools del sub-agente (sandbox, solo lectura) |
| `sources.py` | `GitHubSource` (API REST) y `LocalSource` (diff local), misma interfaz |
| `diff_utils.py` | Parseo de hunks, numeración de líneas, filtros |
| `linters.py` | ruff / rubocop → `Finding` |
| `prompts.py` | Prompts versionables |
| `llm.py` | Fábrica del modelo y salida estructurada |
| `deps.py` / `config.py` | Inyección de dependencias y configuración por env vars |
| `evals/` | Casos con bugs sembrados y runner de métricas |
| `tests/` | Unit tests y tests end-to-end con LLM falso |

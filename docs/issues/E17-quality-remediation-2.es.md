# E17 — Segunda corrección de calidad

[English](E17-quality-remediation-2.md) · **Español**

**Estado de la épica: pendiente.** Origen: la revisión de calidad del código del 2026-12-15, con cada hallazgo, su evidencia y su ubicación en [`docs/quality-review-2026-12-15.es.md`](../quality-review-2026-12-15.es.md). Los IDs de hallazgo (A-, D-, I-, S-, F-, T-, X-, R-xx) remiten a ese documento, no a la primera revisión.

**Orden:** cinco fases, por riesgo. Dentro de cada fase, los issues van en el orden en que conviene hacerlos.

| Fase | Issues | Por qué antes | Esfuerzo |
|---|---|---|---|
| 1. Las escrituras caen donde deben | TW-1701 a TW-1706 | una edición en la pista o el rango equivocados, dada por verificada, es lo peor que Trackwright puede hacerle al proyecto de un usuario | ~6–8 días |
| 2. Los archivos se quedan en el proyecto y los resultados dicen la verdad | TW-1707 a TW-1713 | escrituras fuera del proyecto, archivos sobrescritos, licencias y veredictos de QC que no son ciertos | ~6–8 días |
| 3. Corrección del análisis de audio | TW-1714 a TW-1717 | camas erróneas, un servidor colgado, tiempos que derivan, mediciones corrompidas | ~5–6 días |
| 4. Tests y pruebas de mutación | TW-1718 a TW-1721 | que la suite detecte estas clases de bug a partir de ahora | ~4–5 días |
| 5. Mantenibilidad e infraestructura | TW-1722 a TW-1724 | estructura y arreglos pequeños; ningún bug visible para el usuario | ~5–8 días |

Las fases 1 y 2 deberían publicarse antes de la publicación de E16 (TW-1634): las skills de pódcast lanzan ediciones destructivas y escriben archivos confiando en estas herramientas.

**Reglas para toda la épica:**
- Cada corrección empieza con un test que falla antes de la corrección. La mayoría de los hallazgos traen una sonda en la revisión que puede convertirse en ese test.
- El comportamiento que depende de los tiempos de Cubase (selección, cursor, localizadores, automatización, exportación) se reproduce primero en el simulador con las opciones de retraso de TW-1702, y después se comprueba en Cubase sobre el proyecto de prueba y se anota en el registro de verificación. Nada se declara verificado contra Cubase sin una ejecución registrada.
- Los cambios en el script de Cubase suben `SCRIPT_VERSION` y necesitan el permiso del usuario para instalarlo (destino, contenido y archivo reemplazado), un reinicio de Cubase y verificación en Cubase. Los cambios de script de esta épica se agrupan en TW-1705.
- Las versiones siguen en 0.5.x. Se prefieren cambios de esquema aditivos; un cambio que rompa a los clientes MCP (por ejemplo un argumento obligatorio) se anota como decisión en su issue, con una nota en el changelog, después de preguntar al usuario.
- Documentación en inglés y español, actualizadas a la vez; todo código de error y comportamiento nuevo de una herramienta va al capítulo de herramientas.

## Fase 1 — Las escrituras caen donde deben

### TW-1701 Test de contrato: toda herramienta transmite sus argumentos

- **Estado:** hecho (2026-12-15): `tests/contract/test_tool_forwarding_tw1701.py`. Un servicio espía liga cada llamada registrada a la firma del método real; cada herramienta se llama con valores distintos por argumento, un argumento con el mismo nombre debe llegar sin cambios y cualquier otro debe cambiar la llamada; `dry_run` llega al servicio con el valor por defecto del esquema (true, salvo `cubase_set_position` por la decisión de TW-1401) y como false cuando se da. `server.py` al 100 %. Comprobado a mano que falla con `dry_run=False` en `cubase_plugin_preset` y `cubase_preview`, con `start`/`end` intercambiados en `cubase_track_edges`, con `offset`/`limit` intercambiados y con un `top` perdido. El punto 4 (ninguna herramienta de solo lectura escribe archivos) pasa a TW-1711, que decide la anotación de `cubase_final_qc`
- **Prioridad:** 1 (la primera: es la red de seguridad del resto de la épica)
- **Hallazgos:** T-01; la parte de anotaciones de D-12.
- **Alcance:**
  1. Un espía que sustituye a `CubaseService` y registra el método llamado y sus argumentos con nombre.
  2. Un único test parametrizado sobre todas las herramientas registradas: llamarlas a través del cliente MCP con valores distintivos y comprobar que cada argumento llega al servicio con su nombre.
  3. Toda herramienta que modifica el proyecto o escribe archivos, llamada sin `dry_run`, recibe `dry_run=True`.
  4. Ninguna herramienta anotada como de solo lectura puede escribir un archivo en el proyecto (listar las excepciones a propósito, como la caché de análisis, hasta que TW-1711 decida).
- **Aceptación:** `server.py` al 100 % de cobertura de líneas; cambiar `dry_run=dry_run` por `False` en cualquier envoltorio hace fallar el test.
- **Esfuerzo:** S.

### TW-1702 Selección, cursor y localizadores verificados

- **Estado:** hecho en código (2026-12-15); verificación en Cubase pendiente (necesita el proyecto de prueba). `FakeCubase.lag(kind, calls, times)` retrasa los siguientes cambios de selección, cursor o localizador (`math.inf`: nunca); `select_channel` y el nuevo `require_selected` se detienen con `SELECTION_NOT_APPLIED`; `_move_cursor_seconds` (y el nuevo `_move_cursor_bars`) con `CURSOR_NOT_MOVED`, salvo donde el cursor solo se devuelve o se informa de su posición (`check=False`); `_set_locator_seconds` y el nuevo `require_locators` con `LOCATOR_NOT_SET`. Un borrado de una sola pista comprueba la selección antes de sondear, dividir, seleccionar y borrar; una edición de rango comprueba que los localizadores encierran el rango y no han cambiado justo antes del comando. `settle_timeout` sigue siendo un argumento del constructor hasta el `Timing` de TW-1722. Tests en `tests/unit/test_gui_verification_tw1702.py` (las sondas p05 y p06 de la revisión, una selección cambiada entre la división y el borrado, localizadores movidos antes de la edición, división, exportación, `set_position`)
- **Prioridad:** 1
- **Hallazgos:** I-01, I-02, F-02; la parte de `settle_timeout` de X-04.
- **Alcance:**
  1. Simulador: opciones de retraso y fallo (`lag_selection`, `lag_cursor`, `lag_locators`, `drop_next(op)`), desactivadas por defecto.
  2. `select_channel` lanza `SELECTION_NOT_APPLIED` si el canal base no es el pedido tras la espera.
  3. `_move_cursor_seconds` y `_set_locator_seconds` lanzan `CURSOR_NOT_MOVED` / `LOCATOR_NOT_SET` si no se alcanza el objetivo (dentro de la resolución de la pantalla).
  4. Antes de cada comando destructivo (`_delete_round`, *Select in Loop*, división, llegada de una importación), comprobar de nuevo que la selección y los localizadores son los esperados; si no, parar antes del comando.
  5. `settle_timeout` pasa a ser un ajuste con nombre (compartido con el `Timing` de TW-1722).
- **Tests:** las sondas p05 y p06 de la revisión como tests unitarios con las opciones de retraso: un borrado de una sola pista con la selección retrasada se rechaza y no toca ninguna pista (también con `allowed_tracks`); una edición de rango con el cursor o un localizador retrasados se rechaza antes de borrar; igual para `split_at_locators`, la exportación y `set_position`.
- **Verificación en Cubase:** las ediciones de rango de una pista y de todas las pistas siguen funcionando en el proyecto de prueba, con las comprobaciones nuevas, en un proyecto normal y en uno lento; anotado en el registro de verificación.
- **Esfuerzo:** M.

### TW-1703 Una operación cada vez

- **Estado:** hecho (2026-12-15): `core/locking.py` (`OperationLock`: un bloqueo reentrante de proceso más `flock` sobre `operations.lock` en la carpeta del socket, para que varios servidores MCP sobre un mismo puente también se turnen; `BUSY` con `outcome: not_executed` pasados 10 s, antes de enviar nada). `@operation` lo toma; las lecturas puras (`status`, los listados, lecturas de parámetros, transporte, cambios, proyecto) usan el nuevo `@read_operation`, que no espera y rechaza cualquier escritura con `INTERNAL_ERROR`. `FakeCubase.call` y la memoria de voz son seguros entre hilos. Tests en `tests/unit/test_operation_lock_tw1703.py`; la sonda p07 de la revisión falla 3 de 3 veces si se quita el bloqueo
- **Prioridad:** 1
- **Hallazgos:** I-03, F-06, D-19.
- **Alcance:**
  1. Un bloqueo reentrante de proceso que tome `@operation` en toda herramienta que toque selección, cursor, localizadores, la herramienta de edición, automatización, solo o el transporte.
  2. Entre procesos (varios clientes MCP sobre un mismo puente): un archivo de bloqueo en la carpeta del socket mantenido durante toda la operación, o un arrendamiento en el puente; la decisión se anota en este issue.
  3. Una herramienta que no consigue el bloqueo dentro de su presupuesto responde `BUSY` sin enviar nada.
  4. Seguridad entre hilos de `FakeCubase.call` y de la memoria de voz de `core/ducking.py`.
- **Tests:** la sonda p07 de la revisión (un bucle de selección en paralelo con `edit_range`) nunca borra en la pista equivocada; dos procesos no pueden intercalar operaciones.
- **Esfuerzo:** M.

### TW-1704 Limpieza que ni se detiene antes de tiempo ni oculta el error

- **Estado:** hecho en código (2026-12-15); falta comprobar en Cubase la grabación interrumpida. `restoring()` y `Cleanup` en `core/base.py`: todos los pasos se ejecutan, los fallos van a `details.cleanup_errors` del error original o se convierten en `CLEANUP_FAILED`. `record_automation` para primero el transporte (con `session_free()`, así que también tras recargar el script), libera un toque que se intentó aunque su respuesta agotara el tiempo, y después restaura Write y Read; `_verify`, las ediciones de rango, `track_edges`, `set_position` y `split_at_locators` usan el mismo ayudante. El cliente del puente marca con `outcome: unknown` una escritura cuya conexión se rompió o se cerró sin respuesta. Tests en `tests/unit/test_cleanup_tw1704.py` (sonda p04, una recarga durante la grabación, un TIMEOUT destructivo que se conserva frente a un error de limpieza)
- **Prioridad:** 1
- **Hallazgos:** I-04, I-05, I-08.
- **Alcance:**
  1. Un ayudante `cleanup()`: ejecuta cada paso por separado, reúne los `TrackwrightError` en `details.cleanup_errors` y relanza siempre el error original, conservando su `outcome`.
  2. `record_automation`: parar primero el transporte; enviar siempre `touch:false` si se intentó un toque; después los indicadores; `transport.stop` permitido con una sesión obsoleta.
  3. Usar el ayudante en los `finally` de `ranges`, `writing` y `commanding`.
  4. Puente: una escritura que falla sin agotar el tiempo ("cerró la conexión", `OSError` tras `sendall`) lleva `op` y `outcome: unknown`.
- **Tests:** la sonda p04 de la revisión (un tiempo agotado en cada paso de limpieza deja la reproducción parada y nada tocado); un error de limpieza no sustituye al TIMEOUT de un comando destructivo.
- **Verificación en Cubase:** una grabación interrumpida a propósito deja el transporte parado y Write desactivado.
- **Esfuerzo:** S.

### TW-1705 Script: peticiones que caducan y toques seguros

- **Estado:** hecho en código (2026-12-15), script **1.6.2**; quedan instalarlo en Cubase (con permiso del usuario) y comprobarlo allí. Toda petición lleva `ttl` (el tiempo que quien llama sigue esperando, `make_request(ttl_ms=...)`); el script responde `EXPIRED` (contado en `status.expired`) a una petición en cola más vieja que eso, y el host lo informa con `outcome: not_executed`; los scripts anteriores a 1.6.2 ignoran el campo. `auto.control` valida el valor antes de tocar; `transport.stop` por `cmd.run` y la desactivación de la página liberan todos los controles tocados. El reensamblador del script replica ahora `protocol.Reassembler` (una trama suelta se descarta, el ensamblado más antiguo deja sitio). El arnés de node tiene un reloj que se puede adelantar (`advance`). Tests en `tests/script/test_script_safety_tw1705.py` (cada uno falla con el script 1.6.1) y `tests/unit/test_host.py`. S-04 (un presupuesto de tick ponderado por coste) queda fuera: solo sospechado, sin evidencia de bloqueo
- **Prioridad:** 1
- **Hallazgos:** S-01, S-02, S-03; S-04 si sale barato.
- **Alcance:**
  1. Las peticiones de escritura llevan un `ttl_ms`; el script anota su llegada y responde `EXPIRED` (no ejecutada) a las más viejas; Python lo traduce a `outcome: not_executed`.
  2. `auto.control` valida el valor antes de tocar; todo control tocado se libera en `transport.stop` y en `mOnDeactivate`.
  3. El reensamblador del script replica `protocol.Reassembler` (una trama suelta no borra un ensamblado legítimo; con la tabla llena se descarta el ensamblado más antiguo).
  4. Opcional: un presupuesto por tick ponderado por el coste de cada operación.
  5. Siguiente versión del script; casos de conformidad para las respuestas nuevas.
- **Tests:** tests en node de cada caso; tests en Python de la traducción de `EXPIRED`.
- **Verificación en Cubase:** después de que el usuario instale el script (con permiso) y reinicie Cubase: una escritura encolada con el selector de archivos abierto caduca en vez de ejecutarse tarde; un valor de automatización inválido deja el control sin tocar.
- **Esfuerzo:** S–M.

### TW-1706 La exportación conserva el estado de los solos entre fases

- **Estado:** hecho en código (2026-12-15); queda comprobar en Cubase un confirm temprano y una recarga. La restauración busca cada pista por uid (I-06) e informa de una pista que ya no está; se recuerda cada inicio, también sin cambios de solo, así que un confirm de un inicio desconocido lo dice en `notes` (`verified` sigue comprobando la duración); un confirm que no encuentra el archivo conserva los solos (D-03); los inicios recordados están acotados (32, 24 h) y `session_changes` es un deque acotado (I-11); la línea base de la importación también se compara por uid. Tests en `tests/unit/test_export_state_tw1706.py`, y `test_export_solo_tw1605.py` actualizado al nuevo comportamiento del confirm temprano
- **Prioridad:** 1
- **Hallazgos:** D-03, I-06, I-11.
- **Alcance:**
  1. Un `confirm` sin archivo encontrado conserva el registro de solos y no restaura nada; la restauración ocurre cuando aparecen los archivos, o con `cancel`.
  2. Los cambios de solo se guardan con la sesión y el uid de la pista; al restaurar, el canal se resuelve de nuevo por uid, o la herramienta rechaza con `STALE_SESSION` y lista los solos que hay que restaurar a mano.
  3. El plan de solos se persiste (en el espacio de trabajo si existe; si no, se devuelve al cliente) para que un reinicio del servidor no lo pierda; un `confirm` sin registro añade una nota y no afirma `verified` cuando los solos pueden haber cambiado.
  4. Estado en memoria acotado y con tiempo de vida (`session_changes`, `_import_baselines`, `_export_solo`).
- **Tests:** las sondas p2 (un confirm prematuro y luego uno real) y p09 (start, recarga del script, cancel) de la revisión.
- **Verificación en Cubase:** una exportación de stem con un confirm prematuro restaura los solos solo cuando aparece el archivo.
- **Esfuerzo:** M.

## Fase 2 — Los archivos se quedan en el proyecto y los resultados dicen la verdad

### TW-1707 Una única entrada comprobada al espacio de trabajo

- **Estado:** hecho (2026-12-15). `Workspace.subfolder()` y `workspace_for_write()` son el único camino por el que renders, previews, la caché de análisis y los informes de QC llegan a su carpeta; un `Trackwright/` enlazado da `NO_WORKSPACE` (el análisis corre entonces sin caché), una subcarpeta enlazada `BAD_WORKSPACE`. Los perfiles y los créditos ya pasaban por `_require()`/`file()`, y las importaciones solo registran renders cuya carpeta es la del workspace. Los informes de QC toman el nombre siguiente en vez de sustituir uno (creación exclusiva); `_earlier_effects` lee las claves con `space.file()`; los archivos no UTF-8 o ilegibles dan `BAD_WORKSPACE`/`BAD_PROFILE`; `render list` informa de una procedencia rota en `notes` y lista el resto. Tests en `tests/unit/test_workspace_writes_tw1707.py`
- **Prioridad:** 2
- **Hallazgos:** D-01, D-02, D-17, D-16; la parte del espacio de trabajo de D-21.
- **Alcance:**
  1. `Workspace.subfolder(name)`: rechaza una subcarpeta que sea un enlace simbólico o que no resuelva dentro del espacio de trabajo.
  2. Un ayudante en la base del servicio (`workspace_for_write(sub)`) que usen los renders, las previsualizaciones, la caché de análisis, los informes de QC, los créditos, los perfiles, los efectos y las importaciones, sustituyendo las siete secuencias escritas a mano.
  3. Los nombres de los informes de QC son únicos (nunca se reemplazan).
  4. `_earlier_effects` lee las claves mediante `space.file()`.
  5. `UnicodeDecodeError`/`OSError` traducidos a `BAD_WORKSPACE`/`BAD_PROFILE`; las operaciones de lista informan de un elemento roto en vez de fallar.
- **Tests:** un enlace simbólico en `Trackwright/` y en cada subcarpeta es rechazado por toda herramienta que escribe (renders, previsualizaciones, análisis, informes); una clave absoluta o con `..` en `state.json`; un perfil que no es UTF-8; una procedencia corrupta en `render list`.
- **Esfuerzo:** S–M.

### TW-1708 Renders: nunca sobrescritos, nunca huérfanos

- **Estado:** hecho (2026-12-15). `renders.publish()` da su nombre a un archivo temporal terminado con un enlace duro, y toma el siguiente nombre `-N` si está ocupado (el resultado informa del nombre usado); una procedencia se crea en exclusiva; un fallo tras el WAV lo borra. Los temporales quedan en la carpeta de destino (probado con un espía sobre `mkstemp`). `problems()` devuelve `Problem(code, message)` (`RENDER_MISSING`, `NAME_MISMATCH`, `RENDER_CHANGED`, `SOURCE_GONE`, `SOURCE_CHANGED`) y la guarda de la importación rechaza por código (`details.codes`). Tests en `tests/unit/test_render_files_tw1708.py`; cada corrección se comprobó revirtiéndola (los tests fallan)
- **Prioridad:** 2
- **Hallazgos:** D-06, D-18, T-02, T-16.
- **Alcance:**
  1. Publicar renders, previsualizaciones y procedencias con `os.link` (o creación exclusiva), pasando al número siguiente si hay colisión; nunca `replace` sobre un archivo existente.
  2. Un fallo entre el WAV y su procedencia no deja ninguno de los dos.
  3. Los archivos temporales se crean en la carpeta de destino (el mutante superviviente `dir=None`).
  4. `renders.problems()` devuelve códigos estructurados (`RENDER_CHANGED`, `NAME_MISMATCH`, `SOURCE_GONE`, `SOURCE_CHANGED`); la protección de importación usa los códigos, no palabras de los mensajes.
- **Tests:** un destino ya existente se conserva; dos renders con el mismo nombre; un fallo en cada escritor; un render renombrado se rechaza; un origen desaparecido cuyo nombre contiene "names" solo da una nota; el archivo temporal está en la carpeta de destino; las rutas sin cubrir de `mix_range`/`range_level_db`.
- **Esfuerzo:** S.

### TW-1709 Actualizaciones concurrentes de los archivos del espacio de trabajo

- **Estado:** hecho (2026-12-15). `workspace.file_lock()` (un lock de hilo por archivo más `flock`, nunca a través de un enlace) y `Workspace.locked()` (`Trackwright/.lock`) envuelven la lectura-modificación-escritura de `state.json` en record/forget de `cubase_workspace` y en `record_import`; la caché de análisis vuelve a leer `hashes.json` bajo `analysis/.hashes.lock` antes de añadir. Tests en `tests/unit/test_workspace_lock_tw1709.py` (30 hilos, tres procesos, 30 hashes concurrentes); sin los locks fallan tres de ellos en cada una de tres ejecuciones
- **Prioridad:** 2
- **Hallazgos:** D-07.
- **Alcance:** un bloqueo por espacio de trabajo (un bloqueo de hilo más `fcntl.flock` sobre `Trackwright/.lock`) en cada lectura-modificación-escritura de `state.json` (`_own`, `record`, `forget`, `record_import`) y del `hashes.json` de la caché.
- **Tests:** la sonda p4 de la revisión: 30 llamadas `record` concurrentes conservan 30 elementos; lo mismo entre dos procesos.
- **Esfuerzo:** S.

### TW-1710 Licencias y créditos que se sostienen

- **Estado:** hecho en código (2026-12-15); queda el `cubase_library check` de solo lectura sobre la biblioteca del usuario (necesita su carpeta). Los sidecars recortan el texto antes de validar y rechazan títulos en blanco y licencias de relleno; **no** se exige origen ni URL (decisión: las grabaciones propias no tienen). Los renders `clip` y `bed` de un archivo de la biblioteca guardan un `LicenceRecord` (con el SHA-256 del sidecar) en la procedencia, y se rechazan con `NO_LICENCE` sin un sidecar válido salvo que se dé `licence_confirmed` (registrado como confirmación del usuario). Los créditos toman la licencia de la procedencia y se distinguen por el archivo de origen (sin procedencia, por la licencia entera). El escaneo salta carpetas ocultas, ofrece un enlace solo si él y su sidecar quedan dentro de la biblioteca, y guarda las duraciones por ruta, tamaño y mtime. Tests en `tests/unit/test_licences_tw1710.py`
- **Prioridad:** 2
- **Hallazgos:** D-04, D-08, D-09, D-22.
- **Alcance:**
  1. Sidecars: recortar antes de validar; rechazar licencias vacías y marcadores (`n/a`, `na`, `none`, `unknown`, `?`, …) y títulos en blanco; decidir si se exige una fuente o URL.
  2. Los renders `clip` y `bed` cuyo origen está en una carpeta de la biblioteca leen su sidecar, rechazan uno que falte o no sea válido (un forzado explícito queda registrado) y guardan licencia, atribución, fuente y el SHA-256 del sidecar en la procedencia.
  3. Los créditos salen de la procedencia y usan como clave el archivo de origen, no el título.
  4. Escaneo de la biblioteca: saltar las carpetas ocultas; los enlaces simbólicos tienen que resolver dentro de la raíz de la biblioteca; caché del escaneo por fechas de las carpetas.
- **Tests:** `license="   "`, `" N/A "`, `title=" "` rechazados y listados por `check`; dos sonidos con el mismo título conservan sus dos créditos; un render de un archivo de la biblioteca sin licencia se rechaza; un enlace que sale de la biblioteca no se ofrece.
- **Verificación:** `cubase_library check` sobre la carpeta de biblioteca del usuario (solo lectura) da los mismos resultados que antes para los sidecars válidos.
- **Esfuerzo:** M.

### TW-1711 El QC final solo dice lo que comprobó

- **Estado:** hecho (2026-12-15). `verdict: "no_checks"` y `checked`; decisión sobre el informe: `cubase_final_qc` sigue sin dry run (nunca cambia el proyecto y un informe nunca sustituye a otro, TW-1707) pero deja de estar anotada como de solo lectura (anotaciones `REPORT`); las descripciones de las herramientas de análisis dicen que guardan resultados en la caché del workspace. Los perfiles de entrega ganan `channel_bitrates_kbps` (Apple: mono 64–128, estéreo 128–256, cubierto por la página de Apple) y rechazan un mínimo por encima de un máximo; el códec sale del contenido del archivo cuando soundfile lo lee, con una comprobación `extension` que falla si no coincide; `expected` indica la tolerancia de ±2 %. Se prueban las negativas de `delivery_plan` que faltaban (sin canal de salida, fader a −∞). Tests en `tests/unit/test_final_qc_tw1711.py`
- **Prioridad:** 2
- **Hallazgos:** D-05, D-12, D-13, T-05.
- **Alcance:**
  1. `verdict: "no_checks"` (y un recuento `checked`) cuando ninguna comprobación objetiva aprobó o falló.
  2. El informe pasa a ser una escritura: una acción propia con simulación, o la herramienta anotada como escritura (decisión anotada aquí); las descripciones de las herramientas de análisis dicen que escriben la caché.
  3. Límites de tasa de bits por número de canales en `delivery.toml` (Apple: 64 kbps mono, 128 estéreo, con su fuente); el códec según el formato del archivo, señalando si no coincide con la extensión; la tolerancia indicada en `expected`.
  4. Tests de todas las ramas de QC y del plan de entrega listadas en T-05.
- **Tests:** sin objetivos → `no_checks`; un MP3 estéreo de 96 kbps falla el mínimo de Apple; un WAV renombrado a `.mp3` se señala; límites de tasa de bits a ±2 %; cada rechazo de `delivery_plan`.
- **Esfuerzo:** M.

### TW-1712 Perfiles y rangos protegidos que hace cumplir el servidor

- **Estado:** hecho (2026-12-15). `cubase_edit_range` y los renders `gain`, `level` y `clip` se rechazan con `PROTECTED_RANGE` (ya en el dry run) salvo con `allow_protected`, que se anota en el resultado. El ducking avisa cuando no se puede leer el perfil del episodio. El punto 3 siguió el camino que no rompe nada: `start` conserva su valor por defecto, y el objeto de nivel lleva ahora `voice_sha256` y `voice_start`, así que otro archivo u otro inicio se rechaza con `LEVEL_MISMATCH` (los objetos anteriores no los tienen y no se comprueban). Perfiles: se valida el nombre del programa del episodio, las frecuencias de muestreo deben ser positivas, se rechaza un mínimo de tasa de bits por encima de su máximo (TW-1711), se avisa al sustituir un perfil de entrega incorporado, y `expected_before_sha256` (del `before_sha256` del dry run) rechaza con `CHANGED`. Tests en `tests/unit/test_protected_tw1712.py`, incluida la sonda p3 de la revisión
- **Prioridad:** 2
- **Hallazgos:** D-11, D-14, D-15.
- **Alcance:**
  1. `cubase_edit_range` y los renders `level`, `gain` y `clip` rechazan con `PROTECTED_RANGE` cuando el tramo afectado se solapa con un rango protegido del perfil del episodio, salvo que se fuerce explícitamente (anotado en el resultado).
  2. El ducking con `use_protected` lanza un error o añade una nota cuando no puede leer el perfil del episodio.
  3. El objeto de nivelado lleva el SHA-256 y el inicio del archivo de voz; `render` rechaza si no coinciden; `start` pasa a ser obligatorio en `level` y `duck` (rompe compatibilidad: preguntar antes al usuario, o mantener el valor por defecto y rechazar cuando se sabe que el inicio del archivo es otro).
  4. Perfiles: el nombre del programa validado en `EpisodeProfile`; una nota cuando un programa reemplaza un perfil de entrega incorporado; frecuencias de muestreo positivas y tasas de bits con mín ≤ máx; un argumento `expected_before_sha256` que rechaza con `CHANGED` si el archivo cambió después de la simulación.
- **Tests:** uno por punto, incluida la sonda p3 de la revisión.
- **Esfuerzo:** M.

### TW-1713 Una caché de análisis que sigue a los algoritmos

- **Estado:** hecho (2026-12-15). `ANALYSIS_VERSIONS` (silences, speech, loudness, music) entra en cada clave de la caché, así que nunca se sirven resultados de una versión anterior; las claves de silencios y voz son `asdict()` de sus criterios; el tamaño y el `mtime_ns` se comprueban otra vez tras calcular y no se guarda nada si el archivo cambió (`cache: "off"`). `tests/unit/analysis_versions.json` registra la versión de cada tipo y el hash de los módulos de los que depende (`ANALYSIS_SOURCES`); `test_cache_versions_tw1713.py` falla cuando cambian sin subir la versión (comprobado tocando `reader.py`). La guía de desarrollo explica el procedimiento. La primera ejecución tras este cambio recalcula una vez cada análisis en caché (las claves cambiaron)
- **Prioridad:** 2
- **Hallazgos:** D-10, T-03, A-17.
- **Alcance:**
  1. Una versión por tipo de análisis en la clave de la caché, subida cada vez que cambian los resultados; las entradas de versiones anteriores se ignoran.
  2. Claves construidas a partir de los objetos de criterios (`dataclasses.asdict`), no a mano.
  3. Tamaño y `mtime_ns` comprobados de nuevo tras calcular; no se guarda nada si el archivo cambió.
  4. Un test que falle cuando un módulo de `analysis/` cambia sin subir la versión (por ejemplo un hash del código del módulo anotado junto a su versión).
- **Tests:** cada criterio de silencio y de voz cambiado por sí solo falla la caché; la misma llamada otra vez acierta; una versión anterior falla; un archivo reescrito durante el análisis no se guarda.
- **Esfuerzo:** S.

## Fase 3 — Corrección del análisis de audio

### TW-1714 Las camas musicales mantienen el pulso

- **Estado:** hecho en código (2026-12-15); falta comprobar de oído en Cubase una cama hecha con música del usuario. `render_bed` coloca cada pieza entera y funde sobre el comienzo de la siguiente; la parte que sale es la música que seguía a la pieza anterior en el archivo (A-01); si al archivo le queda menos, eso sale antes, con una nota. Las posiciones de las uniones y la duración ya no restan el fundido. `curve`: `equal_gain` por defecto (dos pasajes idénticos suman el original), `equal_power` a elegir. `plan_bed` rechaza un bucle no más largo que su fundido y un final más corto que él (`parse_bed` también, también tras `align`: A-02), y calcula las repeticiones directamente. Decisión: sin límite frente a la intro, porque el fundido queda ahora después de cada unión, dentro de la pieza siguiente. La salida se reserva de antemano (A-08). Una música más larga que el objetivo se corta ahí con un fundido de salida de hasta 2 s (`fade_out`, A-11). La versión de caché de `music` pasa a 2 (cambió su módulo, no sus resultados). Pruebas: `tests/unit/test_bed_tw1714.py` (rejilla de clics con fundidos de 0,1 y 0,25 s, sin subida en un bucle alineado y +2 dB con igual potencia, los rechazos, un objetivo recortado, sin música tras el bucle, 10 frente a 40 minutos); las expectativas antiguas de `test_music_tw1617` y `test_music_bed_tw1618` se ajustan a las nuevas uniones.
- **Prioridad:** 3
- **Hallazgos:** A-01, A-02, A-08, A-11.
- **Alcance:**
  1. El fundido cruzado mezcla el audio posterior a `loop.end` (saliendo) con el posterior a `loop.start` (entrando), leyendo más allá del final del bucle, con una alternativa cuando no queda audio; la duración y los tiempos de las juntas dejan de restar el fundido.
  2. Una curva de igual ganancia para bucles alineados (o a elegir), para que una junta alineada no tenga salto de nivel.
  3. `plan_bed` y `BedSpec` rechazan un bucle que no es más largo que su fundido (y un fundido más largo que la introducción); repeticiones calculadas directamente.
  4. La salida reservada de antemano y escrita en su sitio.
  5. Una cama más larga que su objetivo se recorta con un fundido, o el resultado lo dice claramente; la descripción de `BedSpec` coincide.
- **Tests:** una rejilla de clics sigue en la rejilla a través de las juntas con fundidos de 0,1 y 0,25 s; sin salto de nivel en un bucle alineado; `loop.seconds <= fade` rechazado; una cama de 40 minutos en tiempo lineal; un objetivo más corto que el archivo.
- **Verificación:** una cama renderizada en el proyecto de prueba con la música del usuario, comprobada de oído en las juntas (anotado en el registro de verificación).
- **Esfuerzo:** M.

### TW-1715 Un único lector de tramas para todos los análisis

- **Estado:** hecho (2026-12-15). `analysis/frames.py`: `iter_blocks` (cada bloque comprobado: los errores de soundfile y una muestra NaN o infinita son `BAD_AUDIO`, esta última con `details.seconds` de la primera), `Frames` (tiempos exactos `size / rate`), `Framer` e `iter_frames` (un paso `prepare` por bloque, para que los estados de los filtros pasen de un bloque al siguiente). `AudioInfo` y `probe` pasan ahí desde `reader.py`. `analysis/dsp.py`: dB de amplitud y de potencia, LUFS, `k_weighting` y un `KWeighting` con estado. La voz, la nivelación (`k_power_bins` devuelve ahora sus valores exactos por segundo), el diagnóstico de voz (los intervalos llevan su duración exacta a cada hallazgo), la sonoridad (`Loudness.step_seconds`, que usan los cambios de nivel y el momento más fuerte del QC) y `reader.measure` leen todos a través de él. El diagnóstico de voz salta las bandas por encima de Nyquist y da esos hallazgos con `measurable: "no"` (la sibilancia a 8 kHz, y también los clics a 6 kHz). Decisión sobre los pesos de canal: los pesos 5.1 para seis canales y los 5.0 para cinco (L R C Ls Rs, el orden del caso 6 de EBU Tech 3341, ahora una prueba a −23,0 LUFS); cualquier otra disposición pesa cada canal 1,0 (un archivo no trae un mapa de canales en el que basarse). Textos corregidos (el silencio digital está por debajo de −120 dBFS, el −inf del corto plazo, los «valores por segundo» de la nivelación); `sibilance_finding` ya no tiene un `rate=48000` oculto. Los resultados a 44,1 y 48 kHz no cambian (las pruebas existentes pasan como estaban); aun así se suben las versiones de caché (silences y speech a 2, loudness y music a 3), y `frames.py` y `dsp.py` se suman a sus fuentes. Fuera del alcance y sin tocar: las tres tablas de sufijos de audio (A-12). Pruebas: `tests/unit/test_frames_tw1715.py` (un evento a 589 s de un archivo de 10 minutos a 22,05 y 11,025 kHz encontrado a menos de 50 ms por la voz, la nivelación, el diagnóstico y la sonoridad a corto plazo; NaN, +inf y −inf rechazados con su tiempo por cinco análisis; archivos que no son audio; diagnóstico de voz a 8 y 6 kHz; sonoridad con 1 y de 3 a 7 canales y el caso envolvente de Tech 3341; tramas y troceador).
- **Prioridad:** 3
- **Hallazgos:** A-03, A-06, A-09, A-10, A-12, A-13.
- **Alcance:**
  1. `iter_frames(path, frame_seconds)`: tiempos de trama exactos (`frame / rate`), una comprobación de valores finitos que rechaza con `BAD_AUDIO` y el tiempo de la primera muestra mala, y los errores de soundfile traducidos a `BAD_AUDIO`.
  2. Voz, nivelado, diagnóstico de voz, sonoridad y `reader.measure` pasados a él; un `dsp.py` para dB de amplitud y de potencia, LUFS y ponderación K.
  3. El diagnóstico de voz salta las bandas por encima de Nyquist (indicadas como no medibles).
  4. Pesos de canal de 5.1 solo con seis canales; otras disposiciones con peso 1,0 o rechazadas (decisión anotada aquí).
  5. Docstrings corregidos; quitado el valor por defecto oculto `rate=48000`.
- **Tests:** un evento al final de un archivo a 22,05 y 11,025 kHz aparece en su tiempo (voz, nivelado, diagnóstico, sonoridad de corto plazo); una muestra NaN y una `inf` dan `BAD_AUDIO` con su tiempo; diagnóstico de voz a 8 kHz; sonoridad con 3, 4, 5 y 6 canales. Los resultados actuales a 44,1 y 48 kHz no cambian (subir de todos modos las versiones de caché de TW-1713).
- **Esfuerzo:** M.

### TW-1716 Pico real a través de los bordes de bloque

- **Estado:** hecho (2026-12-15). `loudness.TruePeak`: cada bloque se sobremuestrea con las últimas 64 muestras del anterior delante; solo cuentan los valores de muestras con 32 muestras de contexto a cada lado, el resto espera al bloque siguiente, y el final del archivo cuenta con ceros detrás, como al sobremuestrear el archivo entero de una vez. Antes, los valores junto a cada borde de 10 s se calculaban con ceros tras el bloque: un desplazamiento de continua de 0,9 leía +0,17 dBTP en vez de −0,91. La versión de caché de loudness pasa a 4. Pruebas: `tests/unit/test_true_peak_tw1716.py`: continua, 20 Hz y continua más 30 Hz a través de tres bordes de bloque coinciden con el sobremuestreo del archivo entero a menos de 0,01 dB a 44,1 y 48 kHz (fallan sin margen y con un margen de 4); senos con picos entre muestras hasta un cuarto de la frecuencia dentro de la tolerancia de Tech 3341 para el pico real (+0,2/−0,4 dB); un archivo de cinco muestras y otro que acaba siete muestras dentro de un bloque; la secuencia del caso 5 de Tech 3341 a ambas frecuencias (−23,0 LUFS). Los archivos de prueba de pico real de la EBU no están en el repositorio: los casos de pico real son aquí señales analíticas, no esos archivos.
- **Prioridad:** 3
- **Hallazgos:** A-04.
- **Alcance:** guardar las últimas muestras de entrada de cada bloque para el siguiente y dar solo las salidas sobremuestreadas cuyo filtro tenga soporte completo; tratar el final del archivo aparte.
- **Tests:** señales de baja frecuencia y con componente continua a través de un borde de 10 s dan lo mismo que sobremuestrear el archivo entero; los casos de pico real de EBU Tech 3341 y más secuencias de conformidad de sonoridad a 44,1 y 48 kHz.
- **Esfuerzo:** S.

### TW-1717 Análisis musical dentro de un presupuesto de memoria

- **Estado:** hecho (2026-12-15). `frames.read_mono` lee el archivo en bloques comprobados en un único canal float32 reservado de antemano; `music.features` calcula el espectrograma de 2048 en 2048 tramas (unos 20 s) y guarda solo el flujo de ataques y los rasgos de bandas y croma, una vez para el tempo y los bucles (y para `seam_score` en una cama); `find_ending` eleva el audio al cuadrado de minuto en minuto. `refine_end` calcula la envolvente solo alrededor de los tramos que compara (1 s de contexto; igual a la del archivo entero con un 0,1 %), y `find_loops` descarta los candidatos duplicados antes de refinarlos, así que solo refina los bucles que devuelve. Medido con `tracemalloc` sobre el patrón de 120 BPM repetido, estéreo de 16 bits a 48 kHz: 10 minutos pasaron de 1,86 GB y 5,1 s a 207 MB y 0,8 s; 20 minutos ocupan 380 MB y 1,6 s, con el mismo tempo y los mismos bucles. Los resultados de las cuatro canciones sintéticas de TW-1617 son idénticos a los de antes; la versión de caché de music pasa a 4 (float32 puede mover el final de un bucle una o dos muestras). No hizo falta un límite de duración más bajo. Pruebas: `tests/unit/test_music_memory_tw1717.py` (20 minutos de estéreo por la herramienta por debajo del tamaño del canal más 200 MB; float32 mono da el mismo tempo, final y bucles; rasgos en trozos de 37 tramas iguales al espectrograma entero; la envolvente local igual a la del archivo; un refinado por bucle devuelto).
- **Prioridad:** 3
- **Hallazgos:** A-07, A-14.
- **Alcance:** leer en float32 y calcular el espectrograma y sus rasgos por trozos (o fijar un límite de duración menor para las herramientas de música, documentado); calcular la envolvente una sola vez en `refine_end` y quitar candidatos duplicados antes de refinar.
- **Tests:** una protección de memoria (pico por debajo de unos cientos de MB para 20 minutos en estéreo), los mismos bucles y tempo que antes en los casos existentes.
- **Esfuerzo:** M.

## Fase 4 — Tests y pruebas de mutación

### TW-1718 Calidad de la suite de tests

- **Estado:** hecho (2026-12-15).
  1. `test_analysis.py`: tramos de ventanas silenciosas y fuertes con un umbral fijo; cada silencio cae dentro de un tramo silencioso y se lee como silencioso, cada tramo silencioso de al menos `min_seconds` (con algo tras el margen) se encuentra donde debe, y un mínimo mayor nunca añade silencios. Cuatro mutantes de `find_silences` (sin el último tramo, sin margen al final, el doble del mínimo, un umbral más laxo) hacen fallar cada uno estas pruebas.
  2. 69 `pytest.raises` sin código sobre errores con código ahora comprueban el código, registrado ejecutando la batería (un plugin de pytest desechable), no supuesto; los tres bucles cuyos casos acaban en códigos distintos comprueban uno por caso.
  3. `parse_seconds`: tras el primer campo, minutos y segundos por debajo de 60; solo dígitos ASCII (`"1:75"`, `"0:99:99"`, `"٣"` no son tiempos; `"90"` y `"75:00"` sí). `tests/unit/test_timefmt.py`, con un ida y vuelta formato/lectura al milisegundo hasta 100 h. Manual actualizado.
  4. Las tres tautologías: las carpetas que hizo `create()`, el inicio por patrón y lectura, y un número mínimo de pulsos antes del `all()`.
  5. Zumbido de 60 Hz y cuatro clics en 40 s (`moderate`) en `test_voice_diagnostics_tw1623.py`; una música sin pulso, bucle ni final en `test_music_tw1617.py`. Esa prueba encontró la nota de "sin final" equivocada: `find_ending` no devuelve nada solo para un archivo de menos de 1 s o que nunca pasa de −60 dBFS (una música que nunca cae recibe un final en su último momento), así que la nota dice ahora eso; la versión de caché de music pasa a 5 (la nota forma parte del resultado guardado). También encontró que **un bordón constante (un acorde sostenido) recibe un tempo con confianza** (0,86, 11 pulsos en 5 s): su flujo espectral es pequeño (picos de 15 frente a cientos en ataques reales) pero periódico. No se cambia aquí, porque el detector de tempo se ajustó de oído; un umbral de ataques que no dependa del nivel necesita su propia issue y escucha.
  6. Los cuatro archivos de prueba que dependen de comportamiento que solo modela el simulador lo dicen en su docstring, con la entrada fechada de `docs/verification.md` donde se observó Cubase.
  7. Propiedades: precedencia de perfiles (gana la capa más alta que fija un valor, con su origen) y el ida y vuelta de `profile_toml` (`test_profiles.py`); `Workspace.file` nunca resuelve fuera del espacio de trabajo, con un enlace simbólico que sale (`test_workspace.py`); nombres de render seguros, estables y nunca un render o procedencia existente (`test_renders.py`); `merge_moments` ordenado, separado al menos `within`, cada motivo una vez (`test_qc.py`); `credits_of` un crédito por archivo de origen o licencia completa con todas sus skills (`test_workspace.py`); `cache_key` distinto para cualquier tipo, hash o parámetro distinto, incluido 1 frente a 1.0 y True (`test_cache.py`). Los archivos nuevos se nombran por módulo (T-14).
- **Prioridad:** 4
- **Hallazgos:** T-06, T-07, T-08, T-09, T-10, T-11.
- **Alcance:**
  1. La propiedad de detección de silencios sobre tramos generados de ventanas silenciosas y sonoras, con comprobaciones de corrección y completitud.
  2. `.code` afirmado en todo `PreconditionFailedError`/`PolicyError`, y `match=` dentro de los bucles.
  3. `parse_seconds`: minutos y segundos por debajo de 60, solo dígitos ASCII; un test de propiedad de ida y vuelta formato/lectura (es un cambio de código: las ediciones destructivas usan estos tiempos).
  4. Aserciones tautológicas sustituidas por valores literales y recuentos mínimos.
  5. Zumbido de 60 Hz, el grado `moderate` de los clics, música sin pulso, sin bucle o sin final.
  6. Los tests que dependen de comportamiento que solo modela el simulador lo dicen en su docstring y enlazan el registro de verificación.
  7. Tests de propiedades donde la revisión los consideró rentables: precedencia de perfiles e ida y vuelta de `profile_toml`, contención de `Workspace.file`, nombres de renders, `merge_moments`, `credits_of`, inyectividad de las claves de caché.
- **Esfuerzo:** M.

### TW-1719 Conformidad del simulador y el script en escrituras

- **Estado:** hecho (2026-12-15). `tests/script/test_conformance.py` compara 17 operaciones más (`ping`, `events`, `da.convert` en ambos sentidos, `da.param.setDisplay`, `pm.collections`, `pm.entries` con y sin filtro, `pm.set` en una ranura de inserción vacía, `sel.step` en ambos sentidos, `transport.setTime`, `transport.setTempo`, `auto.control` con y sin toque, `cmd.run`) y 13 casos de error más (un valor de display que no es texto, sobre un objeto inexistente, con un `expectTitle` equivocado; un uid vacío; un plug-in en una ranura ocupada; una dirección, `which`, display o tiempo vacío incorrectos; un tempo fuera de rango; un control de automatización desconocido, un valor fuera de rango, un comando desconocido). Al escribirlos, leer el script y el simulador lado a lado encontró dos diferencias, ambas corregidas en el simulador y ahora sujetas por estos casos: `da.param.setDisplay` no comprobaba `expectTitle` y comprobaba el objeto antes que el valor (el script rechaza primero un valor que no es texto). Un caso queda fuera a propósito: `pm.entries` con una colección fuera de rango depende de lo que devuelva la API de Cubase, que el arnés de Node no modela y nadie ha observado. F-03: la guarda de escritura del simulador informa de la base del ámbito, el mezclador para `scope="mixer"`, como el script (una prueba de conformidad compara ambos). F-04: `Param.edit_lock`; con él se prueban el rechazo propio del servicio, `PARAM_LOCKED`, y el `PRECONDITION_FAILED` del script para `da.param.set` y `da.param.setDisplay` (`test_service_writing.py`); no se ha visto ningún parámetro bloqueado para edición en Cubase. `docs/development.es.md` actualizado.
- **Prioridad:** 4
- **Hallazgos:** F-01, F-03, F-04.
- **Alcance:** casos de conformidad para `da.param.setDisplay`, las operaciones de presets, `sel.step`, `transport.setTime/setTempo`, `cmd.run`, `auto.control`, `da.convert`, `events` y `ping`; el `base` del simulador con `scope="mixer"`; un campo `Param.edit_lock` para poder probar el rechazo por bloqueo de edición.
- **Esfuerzo:** S.

### TW-1720 Pruebas de mutación para los módulos nuevos, en CI

- **Estado:** hecho, con suelos como trinquete (2026-12-15; el usuario eligió el trinquete en vez de alcanzar ya 85/75).
  1. `[tool.mutmut]` cubre los 27 módulos del plan, en su orden; se selecciona toda la batería unitaria, porque mutmut solo ejecuta los tests que alcanzan cada función mutada (así se alcanza un módulo probado desde otro archivo). Para ello hizo falta: `also_copy` con los archivos que leen los tests de documentación y del plugin, deseleccionar el test real de CoreMIDI (crear puertos MIDI del sistema falla en los trabajadores de mutmut, `OSStatus -2`), y que la guarda de versiones de análisis de TW-1713 se salte dentro de `mutants/`, donde se reescriben las fuentes que resume.
  2. Primera ejecución completa: unos 11.000 mutantes, 28 min con 8 trabajadores; sobrevivieron 2.388. Un script los clasificó por su diff: 368 solo cambian un texto de error o nota (`[message]`, fuera de la tasa), 567 solo otra cadena (`[string]`, a menudo equivalente), 1.453 cambian lógica (`[unreviewed]`). Están en `tests/mutation_baseline.txt` con esa categoría; no se revisaron uno a uno. Tasas sin los mutantes de mensaje: del 69 % (`core/qc`, `core/writing`) al 98 % (`core/timefmt`); unos 6 de los 27 módulos alcanzan el 85/75 % de la revisión. Muertos ahora: el `State.find` del piloto (`and` → `or`; el superviviente de la carpeta temporal en `render_file` ya lo mató TW-1708), y los mensajes de la política, que una ejecución por grupo mostró que sobrevivían o no según los tests que eligiera mutmut (`test_mutation_edges.py` comprueba los siete; `core/policy` pasó del 81 % al 96 %, y su suelo con él).
  3. `scripts/mutation.py` (`run`, `run --group`, `run --changed BASE`, `check`, `baseline`) y `.github/workflows/mutation.yml`: cada noche y a petición, cinco grupos en paralelo (`ipc`, `files`, `core-edits`, `core-tools`, `analysis`) con un tope de 60 min cada uno; en los pull requests, solo los módulos cambiados. El trabajo falla con un superviviente que no esté en la línea base o un módulo por debajo de su suelo en `tests/mutation_thresholds.toml`: la tasa de cada módulo en la primera ejecución, redondeada hacia abajo; `baseline` solo sube un suelo. El grupo `ipc` se ejecutó de principio a fin en local (3 min con 8 trabajadores); el flujo en sí aún no se ha ejecutado en GitHub.
  4. `make mutation` ejecuta el conjunto entero con el mismo script. `tests/unit/test_mutation_config.py` mantiene coherentes los grupos, la matriz del flujo, los suelos y las categorías de la línea base. `docs/development.es.md` reescrito.
  - **Pendiente:** subir los suelos hacia 85/75, módulo a módulo, empezando por `core/qc`, `core/writing` y `core/base`, necesita sus propias issues.
- **Prioridad:** 4
- **Hallazgos:** R-02 y el plan de mutación de la revisión.
- **Alcance:**
  1. `[tool.mutmut]` ampliado en el orden del plan (importación, análisis y caché, timefmt, rangos, escritura, base, exportación, renders, QC y entrega, y después ducking, voz y sonoridad), cada uno con su selección de tests, incluidos los archivos que lo prueban indirectamente.
  2. Matar los supervivientes significativos del piloto (carpeta del archivo temporal, `State.find`, mensajes afirmados con `match=`); los mutantes equivalentes sobre constantes ajustadas, marcados con `# pragma: no mutate`.
  3. Un flujo de CI aparte, nocturno y a demanda, con un tope de tiempo; en las pull requests solo los módulos cambiados; una línea base en el repositorio con los supervivientes revisados; el trabajo falla con un superviviente nuevo o una tasa de muertos por debajo de los umbrales acordados tras la primera ejecución completa (propuesta: 85 % en los módulos de seguridad, 75 % en los de análisis, sin contar los mutantes que solo cambian mensajes).
  4. `make mutation` ejecuta el mismo conjunto en local.
- **Aceptación:** la tasa de muertos de cada módulo del conjunto llega a su umbral, y la línea base está revisada.
- **Esfuerzo:** M.

### TW-1721 Infraestructura de tests

- **Estado:** hecho (2026-12-15). T-12: el test real de CoreMIDI lleva el marcador `coremidi` y solo se ejecuta con `TRACKWRIGHT_COREMIDI=1`, que fija la CI (no depende de `CI`, que también tiene el flujo de mutación, y crear puertos falla en los trabajadores de mutmut); su espera fija de 0,2 s a la conexión es ahora una sonda enviada hasta que el par la oye (las sondas tardías quedan fuera de la comparación). T-15: `HostClient` recibe `clock`, `wait` y `acquire` (los reales por defecto); `tests.support.VirtualClock` solo pasa el tiempo cuando el cliente esperaría, así que los ocho tests de plazos de `test_mutation_host.py` comprueban las esperas exactas (0,4 s en total, nunca los 5 s por defecto) sin esperar; con el tiempo restante sustituido por el de defecto en `call`, fallan dos. Queda un test de plazo en tiempo real en `test_host.py`, para ejercitar los valores por defecto. `test_mutation_host.py` pasó de unos 3 s de esperas reales a 0,6 s en total. La cobertura local es del 97,6 % en vez del 98,3 % porque allí se salta el test de CoreMIDI. T-13: `tests.support.Launcher` y `make_service`, una fixture `project` en `tests/unit/conftest.py`, y `tests/audio.py` (noise, tone, sine, stereo, write); sustituidas 14 clases `Launcher` idénticas, 9 fixtures `project` idénticas y 5 fábricas de servicio, y `test_analysis.py` y `test_loudness.py` usan `tests/audio.py`; los ayudantes de señal de los demás archivos difieren en niveles y firmas y se quedan hasta que se toquen esos archivos. T-14: los archivos de test nuevos se nombran por módulo o herramienta, documentado en `docs/development.es.md` con los ayudantes compartidos y la fila de CoreMIDI de la tabla de tests.
- **Prioridad:** 4
- **Hallazgos:** T-12, T-13, T-14, T-15.
- **Alcance:** el test de puertos CoreMIDI tras un marcador `coremidi` (activo en CI) que sondea en vez de dormir; `tests/audio.py` con las señales sintéticas compartidas y fixtures en `conftest` (`project`, `launcher`, `make_service`); archivos de test nuevos nombrados por módulo o herramienta; un reloj inyectable en los plazos del cliente del host para que los tests no esperen a tiempos agotados reales.
- **Esfuerzo:** M.

## Fase 5 — Mantenibilidad e infraestructura

### TW-1722 Arreglos pequeños de infraestructura

- **Estado:** hecho (2026-12-15); script **1.6.3**, aún no instalado en Cubase. (1) La carpeta del socket sale de la carpeta temporal por usuario de macOS (`confstr`), la misma con `$TMPDIR`, con otro `$TMPDIR` y sin él (comprobado aquí: `env -i` da la misma `/var/folders/…/T/`); en otros sistemas `$TMPDIR` como antes; los tests siguen a `$TMPDIR`, así que ninguno llega a la carpeta del puente real. (2) `events` con `since` lee por secuencia y no quita nada: el script guarda sus últimos 500, responde como mucho 120 cada vez con `more`, cuenta como `dropped` los que se salieron y reinicia la cuenta tras una recarga; cada servidor guarda su propio punto, por sesión del script; sin `since` el script lo entrega todo y vacía el búfer, como antes, y un script anterior ignora `since`. Las páginas son nuevas: 500 eventos (unos 80 bytes cada uno) nunca cupieron en una respuesta de 15 KB, así que la llamada antigua fallaba con `RESPONSE_TOO_LARGE` después de vaciar el búfer. (3) `prepare_socket_dir` rechaza un enlace simbólico antes de `mkdir`, y un archivo en medio, con `BRIDGE_UNAVAILABLE` (un enlace roto lanzaba `FileExistsError`). (4) El instalador borra su `.tw-*.js` si falla la escritura, `chmod` o `replace`. (5) Una carpeta de proyecto solo se deduce con un `.cpr` junto a su `Audio/` (solo nombres de archivo); una carpeta de biblioteca llamada `Audio` ya no cuenta. (6) El ensayo de `cubase_remove_selected_track` dice en `instructions` que una pista de carpeta o de marcadores seleccionada no se ve y se borraría también, y pide la confirmación del usuario; lo dice la descripción de la herramienta, y el manual ya no sugiere `cubase_run_command` para esas pistas (rechaza ese comando). (7) `core/timing.Timing` reúne las esperas del servicio (asentamiento, controles, inicio de grabación, parada y límite por pulso, guardado); las capas por debajo de `core` conservan sus límites con nombre, listados en su docstring; `cli.make_service` devuelve `CubaseService`. No hecho: una sección `[timing]` en la configuración (opcional en el hallazgo).
- **Prioridad:** 5
- **Hallazgos:** I-07, I-09, I-10, I-12, I-14, I-15, X-04.
- **Alcance:**
  1. La carpeta del socket a partir de la carpeta temporal del usuario de macOS, la misma con o sin `$TMPDIR`.
  2. `events` leído por número de secuencia de un búfer circular en el script (va con la siguiente versión del script).
  3. `prepare_socket_dir`: `lstat` antes de `mkdir`.
  4. El instalador borra su archivo temporal si hay fallo.
  5. La deducción de la carpeta del proyecto exige un `.cpr` hermano o excluye las carpetas de la biblioteca.
  6. `remove_selected_track`: el límite documentado, o una confirmación en la simulación.
  7. Una dataclass `Timing` para todos los plazos y esperas; `make_service` tipado.
- **Esfuerzo:** S–M.

### TW-1723 Estructura

- **Estado:** hecho en parte (2026-12-15; complejidad corregida por TW-1724); sin cambios de comportamiento salvo los textos corregidos más abajo. (1) `core/session.CubaseSession` guarda el host, el bloqueo de operaciones (TW-1703), la fijación de sesión y `Cleanup`/`restoring` (TW-1704); `ServiceBase` conserva `call`, `host`, `pinned_session`… como pasarelas, así que herramientas y tests mantienen sus nombres. Los pasos verificados de selección, cursor y localizadores de TW-1702 se quedan en `base` y `project`. (2) **No hecho:** herramientas como clases y un puerto de archivos de proyecto para las herramientas de podcast; `CubaseService` sigue con sus mixins. (3) `server.py` conserva las instrucciones y `build_server`; las 49 herramientas están en `tools/` (`reading`, `writing`, `project`, `podcast_checks`, `podcast_plans`, cada uno con un `register()`), con `TrackArg`, `DryRunArg`… y las anotaciones en `tools/common.py`. `core/models/` tiene un módulo por grupo y exporta todos los nombres como antes; `ProjectSpan` es la base de las regiones de voz, los silencios y los tramos de atenuación. Se compararon los esquemas JSON de los 83 modelos antes y después: idénticos. (4) `atomic_write` y `file_lock` pasaron a `fileio.py`, así que `analysis/cache.py` ya no importa `workspace`; `core/{ducking,leveling,music,qc}` ahora son `duck_planning`, `level_planning`, `music_analyzing` y `final_checking`. (5) Divididas: `_resolve_profile`, `hum_finding` (con sus umbrales con nombre, citando la calibración de TW-1623), `find_loops`, `plan_spans`, `level_voice` y `_apply_transport_move` del simulador; `voice.py` quedó en `voice.py` (lectura) y `voice_findings.py`, `music.py` cedió la cama a `bed.py` (la versión de caché de música pasó a 6, resultados iguales), `rendering.py` cedió las previsualizaciones a `previewing.py` y las peticiones de cama y clip a `render_specs.py`. (6) Eliminados: `PROTECTED_TAG_TOOLS`, `Transport.TIME_BARS`, `WritePolicy.describe()` (solo tests), `music.nearest_zero` y `ZERO_SEARCH`, `installer.STEPS`, `profiles.Layer`. `nearest_zero` nunca se llamaba, así que la descripción del inicio de bucle, «movido a un cruce por cero», era falsa: ahora dice lo que es. D-21: `existing_workspace()` para leer se suma a `workspace_for_write()`. Aceptación: ningún módulo pasa de 500 líneas (el mayor tiene 461). La complejidad **no se cumple** con la medida de la revisión: el McCabe de ruff no encuentra nada por encima de 20, pero radon (`make static`, TW-1724) aún califica D siete funciones: `WorkspaceMixin._own` (22), `ImportMixin._confirm_import` (26), `RenderingMixin.render` (27), `PreviewMixin.preview` (21), `CommandingMixin.split_at_locators` (21), `QualityMixin.final_qc` (23) y `voice._read` (26); quedan por dividir; toda la batería pasa sin cambios salvo importaciones. Pruebas de mutación: `fileio`, `session`, `previewing` y `render_specs` entraron en el alcance (31 módulos), empezando en la tasa que tenía su código (64, 73, 64 y 58 %); una ejecución completa más repeticiones, con tests nuevos que matan lo que habían dejado los movimientos y TW-1721: `policy` 98 %, `host` 87,4 %, `detect` 91 %, `leveling` 86,1 % (`_segment_gain` probado caso a caso), `importing` 80,6 %; no se bajó ningún suelo.
- **Prioridad:** 5
- **Hallazgos:** X-01, X-02, X-03, D-21, A-16, F-05, D-20.
- **Alcance:** pasos graduales hacia la estructura propuesta en la revisión, manteniendo `CubaseService` como fachada para que no cambien los nombres de las herramientas ni los tests:
  1. `CubaseSession` con las primitivas verificadas de TW-1702, el bloqueo de TW-1703 y la limpieza de TW-1704.
  2. Herramientas de Cubase como clases compuestas con una sesión; herramientas de pódcast que dependen de `analysis/` y de un puerto de archivos del proyecto.
  3. `server.py` dividido en módulos `register_*` por grupo con alias `Annotated` compartidos; `models.py` dividido por grupo con una base común de intervalo de tiempo.
  4. `analysis/cache.py` deja de importar `workspace`; renombrados los pares de nombres de `core/` y `analysis/`.
  5. Divididas `_resolve_profile`, `hum_finding`, `find_loops`, `plan_spans`, `level_voice` y `_apply_transport_move`; umbrales con nombre y su fuente.
  6. Código muerto eliminado o usado.
- **Aceptación:** ningún cambio de comportamiento (el test de contrato de TW-1701 y toda la suite pasan sin cambios); ningún módulo de más de 500 líneas; ninguna función por encima de complejidad C fuera del simulador.
- **Esfuerzo:** L.

### TW-1724 Higiene del repositorio

- **Estado:** hecho salvo la publicación (2026-12-15). El apartado Unreleased del CHANGELOG cubre de TW-1606 a TW-1624 y de TW-1701 a TW-1724 en ambos idiomas, con 49 herramientas, el script 1.6.3 y los pasos de actualización (TW-1635 está en curso, así que sus dos correcciones se cuentan en TW-1616). `except RuntimeError:` en los cuatro sitios que nombraban `soundfile.LibsndfileError` a su lado (una subclase, comprobado; `analysis/qc.py` había sumado un cuarto); como `reader.py` forma parte de todo análisis guardado en caché, subieron las cuatro versiones de caché (resultados iguales). `make static` ejecuta radon y vulture con `uv run --python 3.14 --with` (no es una puerta): vulture no encuentra nada con un 80 % de confianza; radon lista siete funciones de rango D, lo que corrige el estado de TW-1723. numpy 2.5.5, pydantic 2.14.4 (pydantic-core 2.50.5) y ruff 0.17.7 son actualizaciones de parche; hypothesis 6.174.1 es menor; toda la batería pasa con ellas. La ejecución completa de mutación de la publicación encontró 24 supervivientes que las anteriores habían contado como matados (falsas muertes, ver más abajo: los mismos mutantes sobreviven con el código de TW-1723, y un test dependía del reloj); tests nuevos (`test_mutation_release.py` y cuatro ampliados) matan 16, los otros 8 solo cambian texto o son equivalentes y así se registran; no se bajó ningún suelo. **El trabajo nocturno falló después, del 2026-12-16 al 2026-12-20**, por dos motivos. (1) Falsas muertes en la línea base local: los trabajadores paralelos de mutmut limpian la misma carpeta temporal de pytest, el que pierde la carrera recibe un `PytestWarning` y `filterwarnings = error` hacía fallar el test que estuviera en marcha (reproducido: 2 de 235 ejecuciones de un superviviente conocido); ahora se ignora solo ese aviso. (2) Tests que dependían de la máquina: el de tiempo lineal de la cama musical (ahora se mide en memoria, no en segundos), el tiempo agotado de una petición y los nombres de los informes (reloj real), y `delivery.toml` (disco que no distingue mayúsculas en el servidor). Tests nuevos para los supervivientes que cambian el comportamiento; los demás se registran con su motivo. A petición del usuario, el flujo ya no se ejecuta cada noche: lo inicia un push a `main` que cambie el código o los tests. **No hecho:** el `.mcp.json` del plugin sigue fijando `trackwright==0.5.0`; cambia con la publicación (TW-1634), que es decisión del usuario.
- **Prioridad:** 5 (la parte del CHANGELOG va con la próxima publicación)
- **Hallazgos:** R-01, R-03, R-04.
- **Alcance:** la sección "Unreleased" del CHANGELOG puesta al día (TW-1606 a TW-1624, 49 herramientas) en los dos idiomas; la versión fijada del plugin publicada con TW-1634; `except RuntimeError:` en los tres sitios redundantes de PEP 758; las herramientas estáticas ejecutadas con Python 3.14 en un objetivo de `make`; actualizaciones de parche de numpy, pydantic, hypothesis y ruff.
- **Esfuerzo:** S.

# Cambios

[English](CHANGELOG.md) · **Español**

## 0.5.1 — 2026-12-15

Skills de producción de podcasts (épica E16: 13 herramientas nuevas y nueve skills nuevas) y la segunda remediación de calidad (épica E17, de TW-1701 a TW-1724). El servidor tiene ahora **49 herramientas**. El script de Cubase pasa de la **1.6.1** a la **1.6.3** (1.6.2 en TW-1705, 1.6.3 en TW-1722), así que hay que reinstalarlo (`trackwright setup` o `trackwright script install --apply`) y reiniciar Cubase. Ninguna de las dos versiones del script se ha comprobado todavía en Cubase.

**Actualizar desde la 0.5.0:**

1. `uv tool upgrade trackwright` y después `trackwright bridge-stop` (el servidor MCP arranca el puente nuevo cuando lo necesita).
2. `trackwright setup` o `trackwright script install --apply`: instala el script 1.6.3; después **reinicia Cubase**. `trackwright doctor`: «script loaded in Cubase» debe indicar 1.6.3.
3. Opcional: añade `[workspace]` con `enabled = true` a `~/.config/trackwright/config.toml`, para que las skills guarden renders, previews, análisis e informes en la carpeta `Trackwright/` del proyecto, y `[library]` con `folders` para la biblioteca de audio con licencia de `podcast-section-transitions` y `podcast-sound-effects`. **La 0.5.0 rechaza una configuración con estas secciones** (las secciones desconocidas son errores).
4. Reinicia tu cliente MCP (en Claude Code, `/mcp`).

- **Segunda remediación de calidad** (de TW-1701 a TW-1724): las correcciones de la revisión de código del 2026-12-15 (`docs/quality-review-2026-12-15.md`): escrituras comprobadas donde caen, archivos dentro del espacio de trabajo, correcciones de los análisis y tests.
- **Higiene del repositorio** (TW-1724): `make static` ejecuta radon y vulture con Python 3.14; `except RuntimeError:` donde se nombraba `soundfile.LibsndfileError` a su lado (es una subclase); numpy 2.5.5, pydantic 2.14.4, hypothesis 6.174.1 y ruff 0.17.7. Subieron todas las versiones de la caché de análisis (silencios 3, voz 3, sonoridad 5, música 7): los resultados guardados se calculan otra vez una sola vez, con los mismos valores.
- **Estructura** (TW-1723): sin cambios de comportamiento. Las herramientas están en `tools/` (un módulo por grupo), los modelos de salida en `core/models/` (con un `ProjectSpan` común), la conexión en `core/session.CubaseSession`; `core/{ducking,leveling,music,qc}` ahora son `duck_planning`, `level_planning`, `music_analyzing` y `final_checking`; `analysis/cache.py` ya no depende del espacio de trabajo (`fileio.py`); código muerto eliminado. La descripción del inicio de bucle ya no promete un cruce por cero que nunca se hacía.

- **Cambios leídos por secuencia** (TW-1722, script 1.6.3): `cubase_poll_changes` ya no vacía el registro del script: el script guarda sus últimos 500 eventos y cada servidor lee desde donde se quedó, como mucho 120 por llamada con `more: true` para volver a llamar y `dropped` para los perdidos antes de leerlos. Antes, 500 eventos no cabían en una respuesta (`RESPONSE_TOO_LARGE`). Un script anterior vacía el registro como antes.
- **Correcciones de infraestructura** (TW-1722): en macOS la carpeta del socket es la carpeta temporal del usuario (`confstr`) y ya no sigue a `$TMPDIR` (en otros sistemas, `$TMPDIR` como antes); un enlace simbólico o un archivo en su lugar da `BRIDGE_UNAVAILABLE`; el instalador del script borra su `.tw-*.js` cuando falla; una carpeta de proyecto solo se deduce de un `.cpr` junto a su `Audio/`.
- **Pistas de carpeta y de marcadores al borrar** (TW-1722): el dry run de `cubase_remove_selected_track` dice en `instructions` que una pista de carpeta o de marcadores seleccionada no se ve y se borraría también, y pide la confirmación del usuario; el manual ya no sugiere `cubase_run_command` para esas pistas.
- **Infraestructura de tests** (TW-1721), para desarrolladores: el test real de CoreMIDI solo se ejecuta con `TRACKWRIGHT_COREMIDI=1` (que pone la CI); `HostClient` recibe un reloj, así que los tests de plazos corren sin esperas reales; `tests.support.Launcher`, `make_service`, un fixture `project` y `tests/audio.py` sustituyen ayudas duplicadas; los tests nuevos se nombran por módulo o herramienta.
- **Mutation testing en la CI** (TW-1720), para desarrolladores: `[tool.mutmut]` cubre 27 módulos; `scripts/mutation.py` y `.github/workflows/mutation.yml` (cada noche, a demanda, y los módulos cambiados en las pull requests) fallan con un superviviente que no está en `tests/mutation_baseline.txt` o un módulo bajo su mínimo en `tests/mutation_thresholds.toml`; `make mutation` ejecuta lo mismo. El workflow aún no se ha ejecutado en GitHub.
- **Conformidad del simulador en escrituras** (TW-1719), para desarrolladores: `tests/script/test_conformance.py` compara 17 operaciones más y 13 casos de error más entre el script y el simulador; corregidas dos diferencias en `da.param.setDisplay` del simulador; `Param.edit_lock` permite probar el rechazo `PARAM_LOCKED`.
- **Calidad de los tests** (TW-1718): propiedades para la detección de silencios, los perfiles, la contención del espacio de trabajo, los nombres de render y las claves de caché; 69 `pytest.raises` comprueban ahora el código de error. Visible: los tiempos rechazan minutos o segundos de 60 o más tras el primer campo y dígitos no ASCII (`"1:75"`); corregida la nota "sin final" del análisis musical (versión de caché de música 5).
- **Análisis musical con memoria acotada** (TW-1717): `cubase_music_analysis` y el render `bed` leen la música como un solo canal float32 y calculan el espectrograma por trozos: 10 minutos en estéreo pasaron de 1,86 GB y 5,1 s a 207 MB y 0,8 s, con el mismo tempo y los mismos bucles. Versión de caché de música 4.
- **True peak entre bloques** (TW-1716): cada bloque se sobremuestrea con las últimas muestras del bloque anterior delante, en lugar de ceros tras cada bloque de 10 s; un offset de continua de 0,9 daba +0,17 dBTP en lugar de −0,91. Versión de caché de sonoridad 4. Probado con señales analíticas y el caso 5 de Tech 3341, no con los archivos de true peak de la propia EBU.
- **Un solo lector de tramas para todos los análisis** (TW-1715): `analysis/frames.py`; una muestra NaN o infinita da `BAD_AUDIO` con `details.seconds`; los tiempos son exactos a cualquier frecuencia (un evento a 589 s encontrado con 50 ms de margen a 22,05 y 11,025 kHz); el diagnóstico de voz indica las bandas por encima de Nyquist con `measurable: "no"`; pesos de canal 5.0 y 5.1 para la sonoridad. Resultados a 44,1 y 48 kHz sin cambios.
- **Las camas musicales mantienen el compás** (TW-1714): el render `bed` coloca cada trozo entero y hace un fundido cruzado hacia el siguiente (`curve`: `equal_gain` por defecto, o `equal_power`); se rechaza un bucle o un final no más largo que el fundido cruzado; la música más larga que el objetivo se corta con un fundido de salida de hasta 2 s (`fade_out`). Falta la comprobación de oído en Cubase.
- **Versiones de la caché de análisis** (TW-1713): `ANALYSIS_VERSIONS` (silencios, voz, sonoridad, música) entra en cada clave de caché, así que nunca se sirven resultados de un algoritmo anterior, y no se guarda nada si el archivo cambió durante el análisis. El primer análisis tras actualizar se recalcula una vez. Versiones actuales: silencios y voz 2, sonoridad 4, música 5.
- **Rangos protegidos aplicados por el servidor** (TW-1712): `cubase_edit_range` y los renders `gain`, `level` y `clip` rechazan con `PROTECTED_RANGE` (ya en el dry run) salvo con `allow_protected`; un objeto de nivelado aplicado a otro archivo de voz u otro inicio da `LEVEL_MISMATCH`; las escrituras de perfiles aceptan `expected_before_sha256` (el `before_sha256` del dry run) y rechazan con `CHANGED`.
- **El QC final dice solo lo que comprobó** (TW-1711): `cubase_final_qc` gana `checked` y `verdict: "no_checks"` y deja de estar anotada como de solo lectura (escribe informes); los perfiles de entrega ganan `channel_bitrates_kbps` (Apple: mono 64–128, estéreo 128–256); el códec sale del contenido del archivo, con una comprobación `extension`; `expected` indica la tolerancia de ±2 %.
- **Licencias y créditos que se sostienen** (TW-1710): se rechazan los sidecars con título vacío o licencia de relleno; los renders `clip` y `bed` de un archivo de la biblioteca guardan la licencia (con el SHA-256 del sidecar) en la procedencia y rechazan con `NO_LICENCE` sin un sidecar válido salvo con `licence_confirmed`; los créditos salen de la procedencia. El escaneo salta carpetas ocultas y enlaces que salen de la biblioteca.
- **Actualizaciones concurrentes del espacio de trabajo** (TW-1709): `state.json` (record, forget, importaciones) y el `hashes.json` de la caché de análisis se leen y escriben bajo un bloqueo de archivo (un bloqueo de hilo más `flock`), así que las llamadas concurrentes, también desde varios procesos, no pierden los cambios de las otras.
- **Renders nunca sobrescritos ni huérfanos** (TW-1708): un render terminado toma el siguiente nombre `-N` si el suyo está ocupado (el resultado indica el nombre usado); las procedencias se crean en exclusiva; un fallo tras el WAV lo borra. Los problemas de un render llevan código (`RENDER_MISSING`, `NAME_MISMATCH`, `RENDER_CHANGED`, `SOURCE_GONE`, `SOURCE_CHANGED`) y la importación rechaza por código (`details.codes`).
- **Un solo camino comprobado al espacio de trabajo** (TW-1707): renders, previews, la caché de análisis y los informes de QC llegan a `Trackwright/` por un único camino comprobado; un `Trackwright/` enlazado da `NO_WORKSPACE` (los análisis corren entonces sin caché), una subcarpeta enlazada `BAD_WORKSPACE`; los informes de QC nunca sustituyen a uno anterior; archivos no UTF-8 o ilegibles dan `BAD_WORKSPACE` o `BAD_PROFILE`.
- **La exportación conserva los solos entre fases** (TW-1706): `cubase_export_mix` restaura los solos por uid de pista e indica una pista que ya no existe; un confirm de un inicio desconocido lo dice en `notes`; un confirm que no encuentra el archivo conserva los solos; los inicios recordados están acotados (32, 24 h). Falta comprobar en Cubase un confirm temprano y una recarga.
- **Script 1.6.2: peticiones que caducan y toques seguros** (TW-1705): cada petición lleva `ttl`; el script responde `EXPIRED` (contado en `status.expired`) a una petición en cola más antigua, indicado con `outcome: not_executed`; `auto.control` valida el valor antes de tocar; parar el transporte y desactivar la página sueltan cada control tocado. Falta instalarlo y comprobarlo en Cubase.
- **Limpieza que ni se para antes ni oculta el error** (TW-1704): se ejecuta cada paso de restauración; los fallos van a `details.cleanup_errors` del error original o pasan a ser `CLEANUP_FAILED`; `cubase_record_automation` para primero el transporte y suelta su toque incluso tras un timeout; una escritura cuya conexión se rompió sin respuesta indica `outcome: unknown`. Falta comprobar en Cubase una grabación interrumpida.
- **Una operación cada vez** (TW-1703): las operaciones toman un bloqueo (`operations.lock` en la carpeta del socket, así que varios servidores MCP sobre un mismo puente también se turnan); tras 10 s una llamada falla con `BUSY` y `outcome: not_executed`, antes de enviar nada. Las lecturas puras no lo esperan.
- **Selección, cursor y localizadores verificados** (TW-1702): seleccionar una pista, mover el cursor y fijar los localizadores se comprueban, y fallan con `SELECTION_NOT_APPLIED`, `CURSOR_NOT_MOVED` o `LOCATOR_NOT_SET`; el borrado de una pista comprueba antes la selección, y una edición de rango comprueba los localizadores justo antes del comando. Probado en el simulador con retardos; falta la verificación en Cubase.
- **Test de contrato del paso de argumentos** (TW-1701), para desarrolladores: `tests/contract/test_tool_forwarding_tw1701.py` comprueba que cada herramienta pasa cada argumento al servicio sin cambios y `dry_run` con el valor por defecto de su esquema (o false cuando se da).

- **Producción de podcasts** (de TW-1606 a TW-1624): render offline y reimportación, perfiles de programa y de entrega, análisis ligados al archivo que midieron, un contrato común de skills (capítulo 7 del manual), la biblioteca de audio con licencia y nueve skills, cada una abajo.

- **Skill `podcast-voice-cleanup`** (TW-1624): diagnostica una voz con `cubase_voice_diagnostics` y la limpia con los plugins instalados (notches y pasa-altos de StudioEQ, DeEsser; parámetros medidos en Cubase) mediante `cubase_insert_plugin` y `cubase_set_parameter`. `cubase_voice_diagnostics` da ahora niveles absolutos, la prominencia de cada armónico del zumbido y la banda de las eses. Probada con una voz sucia sintética.
- **Diagnóstico de voz** (TW-1623): herramienta nueva `cubase_voice_diagnostics`: una pasada sobre la exportación de una voz para espectro, zumbido, ruido, plosivas, clics, sibilancia y reverberación, cada uno con una gravedad, una confianza y los momentos para escuchar; calibrada con fallos sintéticos y validada con la voz de un episodio entero escuchada por el usuario.
- **Skill `podcast-dialogue-leveling`** (TW-1622): herramienta nueva `cubase_leveling_plan` (sonoridad ponderada K solo de la voz en pasos de 10 ms, una ganancia por voz y solo el exceso sobre una tolerancia por segmento, rampas en las pausas) y el proceso `level` de `cubase_render`; la skill hace previews con `cubase_preview` e importa con `cubase_import_audio`. Ejecutada en el proyecto de pruebas con dos voces.
- **Skill `podcast-sound-effects`** (TW-1621): herramienta nueva `cubase_effect_plan` (la voz sobre la que cae un efecto, los solapes con efectos anteriores, su nivel frente a la voz) y la acción `credits` de `cubase_workspace` (`Trackwright/credits.md` con cada licencia registrada); los efectos salen de `cubase_library` y se renderizan con el proceso `clip` de `cubase_render`.
- **Biblioteca de audio con licencia** (TW-1620): `[library] folders` y un sidecar `<archivo>.toml` por sonido (título, tipo, `license` obligatoria, fuente, atribución, usos permitidos, etiquetas); un sonido sin licencia o con `unknown` nunca se ofrece. Herramienta nueva `cubase_library` (`search`, `check`) y la CLI `trackwright library search|check|template`.
- **Skill `podcast-section-transitions`** (TW-1619): herramienta nueva `cubase_transition_plan` (la pausa más cercana, el stinger tras la última frase, su cola audible, las opciones cuando no cabe) y el proceso `clip` de `cubase_render` (ganancia, corte, fundidos, la frecuencia del proyecto); los stingers salen de `cubase_library`, se escuchan con `cubase_preview` y se importan en una pista nueva.
- **Skill `podcast-music-bed`** (TW-1618): una cama de una duración dada a partir de un bucle preparado, una región que marca el usuario (alineada por correlación) o los candidatos de `cubase_music_analysis`; preview de cada unión, uniones dudosas marcadas con `cubase_markers`, la cama importada en una pista nueva. El render `bed` ganó `align`, la posición de las uniones, `seam_score` y la frecuencia del proyecto (`sample_rate`).
- **Análisis de bucles y finales** (TW-1617): herramienta nueva `cubase_music_analysis` (tempo y rejilla de pulsos, bucles puntuados en timbre y armonía sobre compases enteros, una sugerencia de fundido cruzado, el final y su cola) y el proceso `bed` de `cubase_render` (una cama de una duración objetivo, nunca estirada ni excedida). Tempo con 0,1 BPM de margen en música sintética a 75–140 BPM; validado de oído con una cama real.
- **Experimento: ducking dentro de Cubase** (TW-1616): un Compressor con side-chain bombea, así que el render offline sigue siendo el único modo de ducking. Corregido de paso: `cubase_record_automation` deja Read activado tras grabar; las herramientas esperan a que los controles de automatización estén ligados a la pista seleccionada (si no, `CONTROLS_NOT_BOUND`); el residuo de −166 dBFS de las exportaciones cuenta como silencio digital; las exportaciones con `solo` dejan fuera las pistas silenciadas.
- **Skill `podcast-music-ducking`** (TW-1615): exporta voces y música, planifica con `cubase_ducking_plan`, renderiza con `cubase_render` e importa la música atenuada; herramienta nueva `cubase_preview` (una mezcla corta de exportaciones sobre un rango del proyecto, en `Trackwright/previews/`); `cubase_ducking_plan` ganó `previous` y `moments`. Ejecutada en el proyecto de pruebas y aprobada por el usuario tras un preview de antes y después.
- **Planificador de ducking** (TW-1614): herramienta nueva `cubase_ducking_plan` (una envolvente de rectas en dB a partir de las regiones de voz: unidas, sostenidas, sin bombeo, ajustes `hold`/`free`/`depth`, rangos protegidos a nivel completo) y el proceso `duck` de `cubase_render`, con la especificación y el SHA-256 de la voz en la procedencia.
- **Skill `podcast-delivery`** (TW-1613): herramienta nueva `cubase_delivery_plan` (ganancia del fader a partir de un máster, el true peak previsto del formato entregado, un limitador en un slot tras el fader solo cuando el techo lo necesita); la skill lo aplica y comprueba con `cubase_final_qc`, tres rondas como mucho. Ejecutada de principio a fin en el proyecto de pruebas: el MP3 pasó Apple con −16,05 LUFS y −2,50 dBTP.
- **Experimento: objetivo de sonoridad en Elements** (TW-1612): los slots 1–6 de Stereo Out van antes del fader y los 7–8 después; el Brickwall Limiter deja pasar 0,24 dB de picos entre muestras; el MP3 a 128 kbps sube el true peak unos 0,8 dB. Corregido: las duraciones de exportación salen ahora de soundfile (la estimación de afinfo para MP3 se quedaba 6,3 s corta en 46 minutos).
- **Skill `podcast-final-qc`** (TW-1611): herramienta nueva `cubase_final_qc`: comprobaciones por destino de entrega con sus fuentes, `info` para los valores no publicados, avisos de pausas largas, silencio en los extremos, cambios de nivel entre secciones de 10 s y fondo de escala, momentos para escuchar, informe opcional en JSON y Markdown. Probada en el proyecto de pruebas; aún no con el archivo publicado de un episodio real.
- **Skill `podcast-session-audit`** (TW-1610): hace inventario de una sesión (pistas, inserciones, dónde empieza y acaba el audio de cada pista) con `cubase_list_tracks`, `cubase_list_inserts` y la herramienta nueva `cubase_track_edges` (bordes de eventos y extensión de una pista, cursor y selección devueltos a su sitio), y lo registra con `cubase_profile`, cuyo `resolve` devuelve además `episode`. Probada en el proyecto de pruebas.
- **Contrato común de skills** (TW-1609): `docs/manual/07-skill-contract.es.md` (Requires, Inputs, Workflow en siete fases, Safety, Outputs, Ownership), comprobado por `tests/unit/test_plugin.py`; `cubase_workspace` ganó `record` y `forget` para que las skills sean dueñas de lo que crean; `podcast-silence-trim` (que nunca corta un rango protegido) y `noise-gate` reescritas según el contrato.
- **Análisis ligados a una versión del audio** (TW-1608): una caché de análisis con clave del SHA-256 del archivo y los parámetros; `cubase_analyze_audio`, `cubase_measure_loudness` y `cubase_detect_speech` devuelven `source` (archivo, hash, rango del proyecto, `project_saved_after`) y `cache` (`hit`, `stored`, `off`).
- **Perfiles de programa y de entrega** (TW-1607): herramienta nueva `cubase_profile` (`resolve` con el origen de cada valor, `shows`, `delivery`, `write_show`, `write_episode`); perfiles de programa en `~/.config/trackwright/shows/`; destinos de entrega para Apple (−16 LUFS ±1, −1 dBTP), Spotify, YouTube e iVoox con sus fuentes (los tres últimos no publican sonoridad para podcasts).
- **Render y reimportación** (TW-1606): herramienta nueva `cubase_render` (`render` con el proceso `gain`, `list`): WAV de 32 bits float en `Trackwright/renders/` con una procedencia (el SHA-256 del origen y del render); `cubase_import_audio` comprueba con ella la posición de un render y registra el render y su pista en `state.json`. Verificado en Cubase: un render a −6,02 dB es igual al origen × 0,5.

- **Corrección:** `cubase_analyze_audio` podía indicar un silencio de duración cero (inicio igual al fin) cuando el margen dejaba unos microsegundos que el redondeo eliminaba. Encontrado por un test de propiedades.
- **Exportar algunas pistas solas** (TW-1605): `cubase_export_mix` acepta `solo` (pistas que exportar solas; los demás solos se quitan mientras tanto) y deja cada solo como estaba en `confirm`, en la nueva fase `cancel`, o en el momento si el diálogo no puede abrirse, e indica `solo_restored`. Las skills `podcast-silence-trim` y `noise-gate` lo usan en lugar de poner el solo a mano.
- **Actividad vocal** (TW-1604): herramienta nueva `cubase_detect_speech`: regiones de voz de la exportación de una pista de voz en segundos del proyecto (banda vocal con histéresis, hangover, huecos unidos, clics y fragmentos muy por debajo del nivel típico de la voz descartados), validada con un episodio real de 46 minutos. El servidor tiene ahora 36 herramientas.
- **Sonoridad y true peak** (TW-1603): herramienta nueva `cubase_measure_loudness` (ITU-R BS.1770 / EBU R128: sonoridad integrada, momentánea y a corto plazo, rango de sonoridad, pico de muestra y true peak), comprobada con los casos de prueba de EBU Tech 3341 y 3342 y con pyloudnorm; archivos AAC decodificados con `afconvert` de macOS (también para `cubase_analyze_audio`). Dependencia nueva scipy. El servidor tiene ahora 35 herramientas.
- **Espacio de trabajo del proyecto** (TW-1602): `[workspace] enabled` (desactivado por defecto, `WORKSPACE_DISABLED`) y la herramienta `cubase_workspace` (`status`, `init`), para una carpeta `Trackwright/` dentro de la del proyecto con `renders/`, `previews/`, `analysis/`, `reports/`, `state.json` (lo que crearon las skills) y `profile.toml` (perfil del episodio). `trackwright setup` lo pregunta (`--workspace`); `cubase_status` y `doctor` lo muestran. Dependencia nueva `tomli-w`. El servidor tiene ahora 34 herramientas.

## 0.5.0 — 2026-11-15

Skills de productor (épica E15) y el resto de la remediación de calidad (E14, fases 3 y 4). El script de Cubase sigue en la **1.6.1**: ni script nuevo ni reinicio de Cubase. **Cambios incompatibles para los clientes MCP:** una herramienta renombrada y dos valores cambiados (TW-1413, abajo).

**Actualizar desde la 0.4.0:**

1. `uv tool upgrade trackwright` y después `trackwright bridge-stop` (el servidor MCP arranca el puente nuevo cuando lo necesita).
2. Si algún prompt, script o cliente tuyo llama a las herramientas por su nombre: `cubase_remove_selected_tracks` pasa a ser `cubase_remove_selected_track`, `cubase_select_track` recibe `step: "previous"` en lugar de `"prev"` y `cubase_save_project` responde `status: "done"` en lugar de `"saved"`.
3. Opcional: añade `[analysis]` con `enabled = true` a `~/.config/trackwright/config.toml` para usar `cubase_analyze_audio` y las skills. **La 0.4.0 y anteriores rechazan una configuración con `[analysis]`** (las secciones desconocidas son errores), así que no vuelvas con ella a una versión anterior.
4. Opcional: instala el plugin de Claude Code (`/plugin marketplace add impalah/trackwright`, `/plugin install trackwright@trackwright`) y quita después el registro manual (`claude mcp remove trackwright --scope user`), para que las herramientas no aparezcan dos veces.
5. Reinicia tu cliente MCP (en Claude Code, `/mcp`).

- **Plugin de Claude Code y skills de productor** (de TW-1505 a TW-1508): `plugins/claude-code/`, publicado desde este repositorio como marketplace; skills `podcast-silence-trim` y `noise-gate`; capítulo 6 del manual.

- **Skill `noise-gate`** (TW-1507): encuentra las puertas de ruido instaladas (de Cubase o de terceros), mide el ruido y la voz más baja sobre una exportación, traduce el umbral a la entrada de la puerta (faders, ley de panorama) y lo aplica con la aprobación del usuario. `cubase_analyze_audio` devuelve además `quiet_sound_db` y `sound_db`.
- **Corrección:** el valor por defecto de `merge_gap_seconds` de `cubase_analyze_audio` baja de 0,3 a 0,05 s. Con 0,3 s, las sílabas de 250 ms se tomaban por ruidos breves y una frase entera podía salir como silencio.
- **Skill `podcast-silence-trim`** (TW-1506): encuentra y quita los silencios más largos que una duración, cerrando los huecos en todas las pistas; exporta con el usuario, mide con `cubase_analyze_audio`, enseña los cortes y solo corta lo que el usuario aprueba, del final hacia el principio.
- **Plugin de Claude Code** (TW-1505): `plugins/claude-code/` (manifiesto, `.mcp.json` que arranca `uvx trackwright==<versión> serve`, carpeta de skills) y el marketplace en `.claude-plugin/marketplace.json`; `tests/unit/test_plugin.py` mantiene coherentes las versiones, los nombres y las herramientas que nombran las skills.
- **El arranque automático espera a Cubase** (TW-1509): tras arrancar el puente, el servidor repite `hello` hasta que Cubase responde (dentro de `[bridge] autostart_timeout`) antes de enviar la petición, en lugar de fallar la primera con `TIMEOUT`.
- **Herramienta nueva `cubase_analyze_audio`** (TW-1504): ruido de fondo, niveles y silencios de un archivo exportado, en segundos del proyecto; solo lectura, necesita `[analysis] enabled`. El servidor tiene ahora 33 herramientas.
- **Analizador de audio** (TW-1503): el paquete `trackwright.analysis` lee archivos WAV, AIFF, FLAC y Ogg por bloques (numpy y soundfile, dependencias nuevas) y encuentra el ruido de fondo y los silencios, con un umbral relativo al ruido de fondo o absoluto, una duración mínima, márgenes y unión de ruidos breves.
- **Configuración `[analysis]`** (TW-1502): leer archivos de audio es una capacidad propia, desactivada por defecto (`ANALYSIS_DISABLED`) y limitada por `max_seconds` (`TOO_LONG`); `trackwright setup` la pregunta (`--analysis`), y `cubase_status` y `trackwright doctor` la muestran.
- **Higiene del repositorio** (TW-1415): pre-commit (ruff, mypy), Dependabot (uv y GitHub Actions), CONTRIBUTING y SECURITY (inglés y castellano), plantillas de issue y de pull request; reglas de ruff PT, PERF, FURB, ASYNC y TRY; pytest falla con avisos y con tests colgados; dependencias de ejecución limitadas por debajo de su siguiente versión mayor (`mcp<3`, `pydantic<3`, `loguru<1`).
- **Paquete del simulador** (TW-1414): `trackwright.fake` es ahora un paquete por capas (núcleo, edición, automatización, escrituras, lecturas), con los mismos nombres públicos.
- **Consistencia de la API MCP** (TW-1413). **Cambios incompatibles:**
  - `cubase_remove_selected_tracks` pasa a ser `cubase_remove_selected_track`: borra exactamente una pista;
  - `cubase_select_track` recibe `step: "previous"` (antes `"prev"`), como `cubase_plugin_preset`;
  - `cubase_save_project` indica `status: "done"` (antes `"saved"`), como las demás herramientas.

  Además: `cubase_split_at_locators` acepta `unit: "seconds"`; la numeración de slots sigue `insert_slots` (8 en Cubase Elements) y las claves de automatización solo aceptan los envíos (1-4) y slots de inserción (1-2) que vincula el script; cada clase de error coincide con su código (`VERIFY_FAILED`, `NOT_FOUND`, `UNAVAILABLE`); el formato del cursor se lee de Cubase en lugar de ser un texto en castellano escrito en el código.
- **Refactorización del núcleo** (TW-1412), sin cambios de comportamiento: una única función de paginación, formatos de tiempo en `core/timefmt.py`, tags de Cubase por objeto en `core/tags.py`, funciones de selección y cursor compartidas, el compás pasado de forma explícita, un único `JsonObject`. Eliminados: las comprobaciones de referencias que no usaba ninguna herramienta y el error `STALE_REF` que mencionaban los manuales.
- **Tests de integración en directo** (TW-1411): 20 de las 32 herramientas tienen ya tests repetibles contra el Cubase real (lecturas, y escrituras reversibles en la pista de pruebas).
- **Mutation testing** (TW-1410): `make mutation` ejecuta mutmut sobre los módulos de seguridad (87,3 % de mutantes muertos); tests nuevos cierran los huecos que encontró, el más importante que `BridgeHost` no debe reintentar nunca una petición cuyo envío es incierto.
- **Endurecimiento de los tests** (TW-1409): los tests de la política comprueban el código del error; tests de la huella y de `from_config`; tests basados en propiedades del entramado (Hypothesis, nueva dependencia de desarrollo); una comprobación de sintaxis ES5 del script de Cubase; tests con Node de caminos del script que no tenían ninguno (lecturas, errores de protocolo, la cola de peticiones, la caducidad de fragmentos); esperas a eventos en lugar de pausas fijas; un tiempo máximo en el arnés de Node; dobles de test compartidos en lugar de tests que importan tests; los tests de escritura en directo limitados a la pista de pruebas; `mypy` comprueba también los tests. Se arregló una carrera en un test que podía imprimir un «logging error», registrando las respuestas tardías antes de guardarlas.
- **Conformidad entre simulador y script** (TW-1408): un test envía las mismas operaciones al script real y al simulador y compara sus respuestas; el simulador coincide ahora con el script (campos de diagnóstico, el límite de 16 tags, `limit` 0 que devuelve un elemento) y con Cubase (un parámetro de canal que no existe se lee como `process: -1`, que Trackwright trata ahora como ausente). Los tests usan `fake.override()` en lugar de sustituir métodos privados.

## 0.4.0 — 2026-11-14

Fases 1 y 2 de la remediación de calidad (épica E14): seguridad y resultados veraces, robustez del puente y del script de Cubase. Requiere el **script de Cubase 1.6.1**.

**Actualizar desde 0.3.0:**

1. `uv tool upgrade trackwright`
2. `trackwright bridge-stop`: el puente que arrancó la 0.3.0 ignora la sesión que llevan ahora las escrituras. El servidor MCP arranca otro cuando lo necesita.
3. `trackwright setup`: instala el script 1.6.1 (muestra lo que sustituye y pregunta); después, **reinicia Cubase**.
4. Reinicia tu cliente MCP (en Claude Code, `/mcp`) para que cargue las herramientas nuevas. Si registraste el servidor con `uvx --from trackwright==0.3.0`, ese registro sigue ejecutando la 0.3.0: `setup` ahora lo avisa; sustitúyelo con `claude mcp remove trackwright -s user` y `trackwright setup`.
5. `trackwright doctor`: «script loaded in Cubase» debe indicar 1.6.1.

- **Cambio incompatible:** `track` es obligatorio en `cubase_set_parameter` y `cubase_insert_plugin`; sus salidas incluyen `track_uid` para reutilizarlo al aplicar un ensayo.
- **Política de escrituras** (TW-1401): `cubase_run_command` rechaza guardar y borrar pistas (usa las herramientas específicas) y se rechaza, como las ediciones de rango y los cortes en todas las pistas, mientras `[writes] allowed_tracks` tenga pistas; las ediciones de rango en una pista respetan `allowed_tracks`; `cubase_set_parameter` rechaza el enrutado, el nombre y la selección del canal; mover los localizadores del ciclo necesita las escrituras activadas.
- **Sesión fijada a través del puente** (TW-1402): las escrituras llevan la sesión que fijó la herramienta, así que el script las rechaza tras una recarga; una escritura con muy poco tiempo para esperar su respuesta no se envía (`BUSY`). **Reinicia el puente tras actualizar** (`trackwright bridge-stop`): un puente anterior ignora la sesión.
- **Resultados veraces** (TW-1403): una importación solo se confirma con bordes de evento nuevos; un guardado sin carpeta de proyecto conocida queda en `fired`, no en `saved`; una grabación de automatización interrumpida indica `complete: false`; `cubase_set_project` informa de lo aplicado cuando falla una escritura; nunca se adivina entre varios proyectos abiertos; los errores inesperados llegan al cliente como `INTERNAL_ERROR`.
- **Integración continua** (TW-1404): GitHub Actions en macOS ejecuta `make check`, los tests con Node del script de Cubase y la construcción del paquete en cada push y pull request; el umbral de cobertura sube al 95 %.
- **Robustez del puente** (TW-1405): un segundo puente rechazado ya no borra el socket del que está activo (ni abre puertos MIDI); cola de conexiones de 128 y un segundo sondeo antes del arranque automático; tiempo máximo de lectura por cliente; búfer de SysEx acotado; una trama perdida ya no destruye un reensamblado y una tabla llena descarta la entrada más antigua; todo error del socket es un error `BRIDGE_UNAVAILABLE`; tiempos máximos en los subprocesos; nada de directorios del socket enlazados; instalación atómica del script; `--log-level` se valida.
- **`trackwright bridge-stop`** (y `make bridge-stop`): para el puente en marcha a través del pid que él mismo indica. El `pkill -f "trackwright bridge"` documentado no encontraba un puente arrancado automáticamente, que se ejecuta como `python -m trackwright --config … bridge`.
- **Versión del script en ejecución** (TW-1407): `doctor` comprueba que Cubase ejecuta el script del paquete (tras actualizar sin reiniciar Cubase falla y explica qué hacer), y `cubase_status` indica `script_outdated`.
- **Script de Cubase 1.6.0** (TW-1406): las escrituras de parámetros ya no recorren el árbol del mezclador; cada ámbito de DirectAccess comprueba su propia activación; `da.channels` admite como mucho 16 tags; las peticiones aún en cola cuando se desactiva la página reciben `NOT_ACTIVE`; `page.mOnIdle` nunca lanza excepciones a Cubase; los nombres heredados (`toString`) no son operaciones ni comandos; las peticiones incompletas caducan a los ~6 s en vez de ~225 s; `RESPONSE_TOO_LARGE` conserva `op` y `via`. Instálalo con `trackwright setup` y reinicia Cubase.
- **Panel de la superficie** (script 1.6.1): tres líneas fijas dicen qué son los 45 faders (los controles de automatización de `cubase_record_automation`) y que no se muevan ni se asignen; el manual de instalación explica por qué están siempre.
- **Revisión de calidad del código** (`docs/quality-review.es.md`) y su plan de remediación, la épica E14: agujeros de la política de escrituras, fijación de sesión en el puente, resultados veraces, robustez, conformidad entre simulador y script, mutation testing e integración continua.
- **Enlaces del proyecto:** `Repository` e `Issues` (GitHub) en los metadatos del paquete; el README enlaza en GitHub la versión en castellano, la documentación y la licencia, enlaces que también funcionan en PyPI.
- **Documentación:** la instalación desde el código fuente clona el repositorio de GitHub; las rutas locales se sustituyen por otras genéricas.

## 0.3.0 — 2026-11-13

Primera versión publicada en PyPI: `uv tool install trackwright`.

- **`Makefile`** con las tareas habituales (comprobaciones, tests, build, publicación, doctor, script de Cubase…), siempre a través de uv; `make help` las lista.
- **Publicación en PyPI** (TW-1303): el paquete pasa a llamarse **`trackwright`** (antes `trackwright-mcp`) y se instala con `uv tool install trackwright`.
  - Licencia **AGPL-3.0-or-later** (archivo `LICENSE`, metadatos según PEP 639).
  - README reescrito para el usuario final; el índice de la documentación pasa a `docs/README.md`.
  - `setup` registra en Claude Code la ruta absoluta de `trackwright` (instalado con `uv tool`), o `uvx --from trackwright==<versión> trackwright serve` cuando se ejecuta con `uvx`, fijado a la versión del script que instala.
- **Enfoque:** Trackwright se presenta como un servidor MCP independiente para DAW cuya primera implementación es Cubase. La documentación habla de clientes MCP en general (probado con Claude Code) y explica cómo conectar GitHub Copilot en VS Code (aún sin probar). Los tutoriales y la referencia de herramientas hablan de «el asistente» e indican que se probaron con Claude Code y Cubase.
- **Documentación en inglés**, con traducción al castellano de cada documento en un archivo hermano `*.es.md`. Nombres de archivos y carpetas en inglés (`docs/tutorials`, `docs/reference`, `docs/manual/01-installation.md`…). `tests/unit/test_docs.py` comprueba que cada documento tiene su traducción y que los enlaces y anclas no cambian de idioma.
- **Instalación guiada** (TW-1301): `trackwright setup` instala el script de Cubase, crea la configuración si no existe (escrituras y guardado desactivados por defecto) y registra el servidor en Claude Code. Cada paso se muestra y se confirma; `--yes PASO` para no preguntar. Termina con `doctor`.
- `doctor` muestra también `[writes] save` y, con `autostart`, explica que el puente arranca con el servidor MCP.
- **Transporte MIDI con CoreMIDI vía `ctypes`** (TW-1302), por defecto en macOS:
  - el paquete es Python puro y no necesita compilar nada (ni Xcode);
  - `mido` y `python-rtmidi` quedan comentados en `pyproject.toml`; el transporte basado en ellos se conserva y se elige con `[bridge] backend = "rtmidi"`.

## 0.2.0 — 2026-11-13

Épica E12 cerrada (TW-1201 a TW-1212): 32 herramientas, script Cubase 1.5.5.

- **Presets de plugins** (TW-1205):
  - herramienta `cubase_plugin_preset` (siguiente o anterior), verificada por el cambio de parámetros; pide un clic en la ventana del plugin la primera vez;
  - **script 1.5.5**, con `Preset / Next` y `Previous`.
- **Ajustes del proyecto** (TW-1210):
  - herramienta `cubase_set_project`: ciclo, metrónomo, precuenta, punch, uso del pre-roll y post-roll, clic al reproducir y al grabar, y nivel del clic, con relectura;
  - `cubase_get_project` da el nivel del clic como 0–127.
- **Importar audio** (TW-1203):
  - herramienta `cubase_import_audio` en dos fases: pista, posición y selector de Cubase; después, la confirmación por sondeo de bordes y la copia en el proyecto;
  - **script 1.5.4**, con `File / Import Audio File`.
- **Guardar el proyecto** (TW-1202):
  - herramienta `cubase_save_project` (`save` o `new_version`), con permiso propio `[writes] save`, desactivado por defecto, y verificación por la fecha de los `.cpr`;
  - **script 1.5.3**, con `File / Save` y `Save New Version`.
- **Exportar la mezcla** (TW-1204):
  - herramienta `cubase_export_mix` en dos fases: el rango (o todo el audio) y el diálogo de Cubase; después, la confirmación del archivo y de su duración;
  - **script 1.5.2**, con `File / Export Audio Mixdown`.
- **Borrado en una sola pista** (TW-1212): `cubase_edit_range` con `track` y `action: "delete"`. Corta, borra los trozos uno a uno, verifica e informa de los pasos de deshacer.
- **Edición por rangos en segundos** (TW-1211):
  - herramienta `cubase_edit_range` (`delete`, `delete_time`, `cut_time`, `insert_silence`, `crop`), con verificación por sondeo de los bordes de los eventos;
  - **script 1.5.1**, con 14 comandos de edición, herramienta y sondeo.
- **`cubase_set_position` en segundos:** verifica con la pantalla de segundos de Cubase y coloca los localizadores mediante el cursor. **Corrige** los localizadores en segundos, que antes quedaban en otra posición.
- **Propiedades del proyecto** (TW-1209):
  - herramienta `cubase_get_project`: compás, ciclo, punch, pre-roll y post-roll, metrónomo, precuenta, estado del transporte, modos de grabación y carpeta del proyecto;
  - `cubase_record_automation` usa el compás del proyecto en lugar de suponer 4/4.
- **Arranque automático** (TW-1201):
  - `trackwright serve` arranca el puente si no está en marcha (`[bridge] autostart`, activado por defecto), sin duplicarlo;
  - herramienta `cubase_launch`, que abre Cubase (opcionalmente con un proyecto) y espera al script;
  - sección de configuración `[cubase]`.
- **Unidades reales en la automatización** (TW-1208):
  - los puntos de `cubase_record_automation` aceptan `plain` (dB, Hz…), que Cubase convierte con exactitud;
  - herramienta nueva `cubase_convert_value`, de solo lectura;
  - `cubase_list_automation_targets` indica si cada parámetro admite unidades reales (`converts_units`).
- **Automatización** (TW-1207):
  - herramientas `cubase_list_automation_targets` y `cubase_record_automation`: graban curvas de volumen, panorama, envíos, EQ del canal, pre-filtro y parámetros de plugins de inserción, reproduciendo el proyecto, con verificación opcional;
  - **script 1.4.0**, con 45 controles de automatización activos en la superficie y las operaciones `auto.control` y `auto.list`;
  - el simulador reproduce y graba automatización.
- **Script 1.2.2:** comandos `Transport / Start` y `Stop` (`transport.start`, `transport.stop`), para reproducir sin intervención del usuario. Nunca graba.
- **Script 1.2.1:** fader de automatización experimental (TW-1206, variante B2), **desactivado** (`AUTOMATION_FADER_ENABLED = false`), y la operación `auto.fader`, que responde `UNSUPPORTED` mientras esté desactivado. La versión de prueba se genera con `experiments/tw1206/build.py`.
- **Script 1.2.0:** comandos de automatización (modos Touch, Auto-Latch y Cross-Over, siguiente modo y escritura en las pistas seleccionadas) para el experimento TW-1206. Clase `unknown` hasta observarlos.
- **Script 1.1.0:** panel de estado en la superficie MIDI Remote (TW-1101): título con la versión, pista seleccionada y lámpara de actividad. Solo usa mecanismos verificados en Cubase 15. Las operaciones no cambian.
- **Experimento TW-1101** (`experiments/tw1101/README.md`): protocolo y resultados, en `docs/verification.es.md`.
- **`trackwright script install --file <script>`:** instala otro script, como el del experimento.
- **Simulador:** «Locate Next Marker» sin marcador siguiente va al final del último evento, como en Cubase 15.

## 0.1.0 — 2026-11-12

Primera versión, basada en el diseño verificado en la prueba de concepto `cubase-mcp-poc`.

- **Servidor MCP `trackwright`** con 21 herramientas: 9 de lectura, 7 de escritura y navegación, y 5 basadas en comandos.
- **Script MIDI Remote** `Trackwright_Bridge.js` 1.0.0, con su instalador (`trackwright script install`).
- **Puente** con puertos virtuales CoreMIDI e IPC por socket Unix privado.
- **Seguridad:** solo lectura por defecto, ensayo (`dry_run`) en todas las escrituras, verificación por relectura, sin reintentos y referencias opacas validadas.
- **Simulador** `FakeCubase` y modo `trackwright serve --simulate`.
- **Diagnóstico** `trackwright doctor`.
- **Pruebas:** unitarias, de contrato MCP, del script con Node.js, de extremo a extremo y de integración opcionales contra Cubase.
- **Documentación:** manuales, tutoriales, arquitectura, desarrollo e issues.
- **Endurecimiento** tras una revisión independiente (épica E10):
  - sesión fijada durante cada herramienta;
  - borrado solo con selección única;
  - paginación del filtro de parámetros sin pérdidas;
  - plazo único con `BUSY` en el puente;
  - `INTERNAL_ERROR` con resultado desconocido;
  - cambios ya aplicados en los errores parciales;
  - `expectTitle` comprobado en el script.

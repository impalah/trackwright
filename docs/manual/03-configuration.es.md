# Referencia de configuración

[English](03-configuration.md) · **Español**

Trackwright funciona **sin archivo de configuración**. Por defecto es de solo lectura: ninguna herramienta modifica el proyecto hasta que habilites las escrituras.

## Dónde se busca el archivo

| Orden | Ubicación |
|---|---|
| 1 | La ruta indicada con `--config <archivo>` en la línea de comandos |
| 2 | La ruta de la variable de entorno `TRACKWRIGHT_CONFIG` (si la defines, el archivo debe existir) |
| 3 | `~/.config/trackwright/config.toml` (opcional) |

Para ver la configuración efectiva, ya combinada:

```sh
uv run trackwright config
```

## Ejemplo completo

```toml
# ~/.config/trackwright/config.toml

[bridge]
to_cubase_port = "Trackwright To Cubase"
from_cubase_port = "Trackwright From Cubase"
# socket_dir = "/private/tmp/mi-directorio"   # por defecto: <carpeta temporal del usuario>/trackwright-<uid>
request_timeout = 3.0
write_timeout = 5.0
backend = "auto"           # coremidi en macOS (sin compilar); rtmidi como alternativa
autostart = true            # serve arranca el puente si no está en marcha
autostart_timeout = 10.0

[cubase]
app = "Cubase 15"
launch_timeout = 120.0

[writes]
enabled = true
allowed_tracks = ["POC-TEST", "Voz"]   # vacío = todas las pistas
save = false                           # true = cubase_save_project puede guardar el .cpr

[analysis]
enabled = false                        # true = se pueden leer y analizar los archivos de audio que exportes
max_seconds = 14400                    # archivo más largo que se analiza (4 horas)

[workspace]
enabled = false                        # true = las skills pueden escribir una carpeta Trackwright/ en la del proyecto

[logging]
level = "INFO"
file = "~/Library/Logs/trackwright/trackwright.log"

[script]
# install_dir = "~/Documents/Steinberg/Cubase/MIDI Remote/Driver Scripts/Local/trackwright/bridge"
```

Las claves desconocidas se rechazan con `CONFIG_ERROR`, para que una errata no pase desapercibida.

## `[bridge]`

| Clave | Por defecto | Descripción |
|---|---|---|
| `to_cubase_port` | `"Trackwright To Cubase"` | Puerto virtual por el que Python escribe. Cubase lo ve como **entrada** del script. |
| `from_cubase_port` | `"Trackwright From Cubase"` | Puerto virtual por el que Python lee. Cubase lo ve como **salida** del script. |
| `socket_dir` | `<carpeta temporal del usuario>/trackwright-<uid>` | Directorio privado (permisos 0700) del socket local `bridge.sock`. En macOS la carpeta temporal del usuario la da el sistema (`/var/folders/…/T/`), la misma tenga o no `$TMPDIR`, así que todos los clientes MCP encuentran el mismo puente (TW-1722); en otros sistemas es `$TMPDIR`. No uses un volumen montado con `noowners`. |
| `request_timeout` | `3.0` | Segundos de espera de una lectura (entre 0,05 y 30). |
| `write_timeout` | `5.0` | Segundos de espera de una escritura (entre 0,05 y 30). Tras un timeout, el resultado es desconocido: Trackwright no reintenta. |
| `backend` | `"auto"` | Transporte MIDI. `coremidi`: CoreMIDI desde Python con `ctypes`; es Python puro, sin compilar nada (macOS). `rtmidi`: mido + python-rtmidi, para otras plataformas o como alternativa; hay que descomentar esas dependencias en `pyproject.toml`. `auto`: `coremidi` en macOS y `rtmidi` en el resto. |
| `autostart` | `true` | Si `trackwright serve` no encuentra el puente, lo arranca como proceso independiente. No lo duplica si ya existe, y su log va a `bridge.log` dentro de `socket_dir`. |
| `autostart_timeout` | `10.0` | Segundos de espera a que el puente arrancado acepte conexiones, y después a que Cubase responda a través de él: Cubase tarda un momento en enlazarse a los puertos virtuales nuevos (entre 0,5 y 60). |

Si cambias los nombres de los puertos, el script de Cubase no los encontrará, porque también los lleva escritos. Déjalos como están salvo que sepas lo que haces.

## `[cubase]`

| Clave | Por defecto | Descripción |
|---|---|---|
| `app` | `"Cubase 15"` | Nombre de la aplicación para `open -a` y del proceso para `pgrep -x`. Cámbialo si usas otra versión, por ejemplo `"Cubase 14"`. |
| `launch_timeout` | `120.0` | Segundos que `cubase_launch` espera a que el script responda tras abrir Cubase (entre 5 y 600). |

## `[writes]`

| Clave | Por defecto | Descripción |
|---|---|---|
| `enabled` | `false` | Interruptor general. Con `false`, las escrituras fallan con `WRITES_DISABLED`; los ensayos (`dry_run`) y la navegación siguen funcionando. |
| `allowed_tracks` | `[]` | Nombres de pista que se pueden modificar. Vacío significa todas. Fuera de la lista: `NOT_ALLOWED`. Mientras tenga pistas, también se rechazan las operaciones que pueden cambiar cualquier pista: ediciones de rango y cortes en todas las pistas, y `cubase_run_command`. |
| `save` | `false` | Permite que `cubase_save_project` **guarde el archivo del proyecto en disco**. Es independiente de `enabled`, y hacen falta las dos. Sin él: `SAVE_DISABLED`. Los ensayos funcionan siempre. |

Qué cuenta como escritura:
- **Escritura** (sujeta a `[writes]`): parámetros, mezcla, nombre, plugins, tempo, marcadores, borrado y división de eventos, comandos.
- **Navegación** (siempre permitida): seleccionar una pista, mover el cursor o los localizadores, saltar entre marcadores.

## `[analysis]`

Lectura de audio (TW-1502). Trackwright solo lee las muestras de un archivo de audio para medirlo (silencios, ruido de fondo, niveles): no cambia nada en Cubase ni envía nada a ningún sitio, solo devuelve las medidas. Es independiente de `[writes]`.

| Clave | Por defecto | Descripción |
|---|---|---|
| `enabled` | `false` | Permite leer archivos de audio para analizarlos. Sin ella: `ANALYSIS_DISABLED`. |
| `max_seconds` | `14400` | Archivo más largo que se analiza, en segundos (4 horas; de 1 a 86400). Los más largos: `TOO_LONG`. |

## `[workspace]`

El espacio de trabajo del proyecto (TW-1602): una carpeta `Trackwright/` dentro de la carpeta del proyecto abierto, junto a `Audio/` y `Mixdown/`, donde las skills guardan renders, preescuchas, análisis, informes, el perfil del episodio (`profile.toml`) y lo que han creado (`state.json`). Trackwright nunca escribe nada más en la carpeta del proyecto.

| Clave | Por defecto | Descripción |
|---|---|---|
| `enabled` | `false` | Permite crear y escribir `Trackwright/` dentro de la carpeta del proyecto. Sin ella: `WORKSPACE_DISABLED` (consultar su estado sigue funcionando). |

También cubre los **perfiles de programa** (TW-1607) en `shows/` junto al archivo de configuración (`~/.config/trackwright/shows/<programa>.toml`): `cubase_profile` solo los escribe con esta clave activada, tras un dry run.

## `[library]`

La biblioteca de audio con licencia (TW-1620): carpetas con música, cortinillas, efectos y ambientes que el usuario puede usar. Cada sonido necesita un archivo al lado, `<archivo>.toml` (`march.mp3` → `march.mp3.toml`), con su `title`, `kind` (`music`, `stinger`, `effect`, `ambience`, `voice`, `other`), **`license`** (obligatoria: un sonido sin ella, o con `unknown`, nunca se ofrece), `license_url`, `source`, `attribution` (el crédito que hay que dar), `allowed_uses` (por ejemplo `["podcast", "youtube"]`), `restrictions`, `tags`, `acquired` y `notes`. Trackwright solo lee estas carpetas y nunca descarga nada.

| Clave | Por defecto | Descripción |
|---|---|---|
| `folders` | `[]` | Carpetas de la biblioteca, recorridas recursivamente. `trackwright library template <archivo>` imprime un archivo para rellenar; `trackwright library check` lista los sonidos que quedan fuera. |

## `[logging]`

| Clave | Por defecto | Descripción |
|---|---|---|
| `level` | `"INFO"` | `TRACE`, `DEBUG`, `INFO`, `SUCCESS`, `WARNING`, `ERROR` o `CRITICAL`. También con `--log-level`. |
| `file` | sin archivo | Archivo de log adicional. Rota a los 10 MB y conserva 5 archivos. |

Los logs van siempre a **stderr**, nunca a stdout, porque con `trackwright serve` stdout transporta el protocolo MCP.

## `[script]`

| Clave | Por defecto | Descripción |
|---|---|---|
| `install_dir` | `~/Documents/Steinberg/Cubase/MIDI Remote/Driver Scripts/Local/trackwright/bridge` | Carpeta donde `trackwright script install` copia `Trackwright_Bridge.js`. |

## Variables de entorno

| Variable | Uso |
|---|---|
| `TRACKWRIGHT_CONFIG` | Ruta del archivo de configuración. |
| `TMPDIR` | Base del directorio del socket por defecto, salvo en macOS (ver `socket_dir`). |
| `TRACKWRIGHT_INTEGRATION`, `TRACKWRIGHT_ALLOW_WRITES`, `TRACKWRIGHT_TEST_TRACK` | Solo para los tests de integración (ver [desarrollo](../development.es.md)). |

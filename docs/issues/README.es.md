# Issues y épicas de Trackwright

[English](README.md) · **Español**

Las issues documentan cada unidad de trabajo **antes** de implementarla. Al cerrarla se actualiza su estado y se enlaza el commit.

- **Fuente de requisitos:** `docs/mcp-design.md` y `docs/findings.md` de la POC (`../cubase-mcp-poc/`). Cada issue de herramienta cita la evidencia de runtime en la que se apoya.
- **Estados:** `pendiente` → `en curso` → `hecha` (con commit) · `bloqueada` (con motivo).
- **Identificadores:** `TW-<épica><número>`, por ejemplo `TW-0203` (épica 02, issue 03).

## Épicas

| Épica | Título | Archivo |
|---|---|---|
| E01 | Fundaciones del proyecto | [E01-foundations.es.md](E01-foundations.es.md) |
| E02 | Comunicación con Cubase (protocolo, transporte, cliente, puente) | [E02-communication.es.md](E02-communication.es.md) |
| E03 | Script MIDI Remote de Trackwright | [E03-midi-remote-script.es.md](E03-midi-remote-script.es.md) |
| E04 | Núcleo del servidor MCP | [E04-mcp-core.es.md](E04-mcp-core.es.md) |
| E05 | Herramientas de lectura | [E05-read-tools.es.md](E05-read-tools.es.md) |
| E06 | Herramientas de escritura | [E06-write-tools.es.md](E06-write-tools.es.md) |
| E07 | Herramientas basadas en comandos de Cubase | [E07-command-tools.es.md](E07-command-tools.es.md) |
| E08 | Documentación de usuario: manuales y tutoriales | [E08-documentation.es.md](E08-documentation.es.md) |
| E09 | Calidad y pruebas | [E09-quality-testing.es.md](E09-quality-testing.es.md) |
| E10 | Endurecimiento tras la revisión independiente | [E10-hardening.es.md](E10-hardening.es.md) |
| E11 | Panel de estado en la superficie MIDI Remote | [E11-status-panel.es.md](E11-status-panel.es.md) |
| E12 | Funcionalidades ampliadas (arranque, guardar, importar y exportar, presets, automatización, propiedades del proyecto, edición por rangos). **Cerrada** (TW-1201 a TW-1212) | [E12-extended-features.es.md](E12-extended-features.es.md) |
| E13 | Distribución: instalación guiada, transporte CoreMIDI sin compilación y canal de distribución | [E13-distribution.es.md](E13-distribution.es.md) |
| E14 | Remediación de calidad (a partir de la revisión de calidad del código del 2026-11-14) | [E14-quality-remediation.es.md](E14-quality-remediation.es.md) |
| E15 | Skills de productor: plugin de Claude Code y análisis de audio | [E15-producer-skills.es.md](E15-producer-skills.es.md) |
| E16 | Skills de producción de podcast (a partir de la lluvia de ideas del 2026-11-15) | [E16-podcast-production.es.md](E16-podcast-production.es.md) |
| E17 | Segunda corrección de calidad (a partir de la revisión de calidad del código del 2026-12-15) | [E17-quality-remediation-2.es.md](E17-quality-remediation-2.es.md) |

## Criterios comunes a todas las issues

- **Herramientas:** solo `uv`.
  - Dependencias con `uv add`; ejecución con `uv run`.
  - Prohibidos `pip`, `uv pip`, `venv`, `virtualenv`, `pipx`, `conda`, `poetry` y `requirements.txt`.
- **Logs:** con `loguru`. El módulo `logging` de la biblioteca estándar solo se toca para redirigir los logs de dependencias hacia loguru (E01).
- **Calidad:**
  - `uv run ruff check` y `uv run ruff format --check` sin errores;
  - `uv run mypy` en modo `strict` sin errores;
  - cobertura de tests unitarios ≥ 95 % (`fail_under` en `pyproject.toml`).
- **Documentación:** cada funcionalidad visible para el usuario se refleja en los manuales (E08).
- **Honestidad de la evidencia:** lo que solo se ha probado con el simulador se marca así; no se declara verificado contra Cubase sin una ejecución real registrada.

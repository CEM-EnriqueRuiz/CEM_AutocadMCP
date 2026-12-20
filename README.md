# CEM_AutocadMCP

El servidor MCP de AutoCAD de Cemengal: Claude lee, dibuja, borra y exporta en el dibujo abierto de un AutoCAD o Civil 3D
que ya tienes en marcha, por COM. Nunca arranca AutoCAD, y nunca guarda ni crea un dibujo.

Son tres piezas, y la segunda y la tercera van en tu equipo:

1. **El servicio**, junto a CEM_API en el servidor: comprueba quién eres y tu rol, y lleva cada llamada a tu propio AutoCAD.
2. **El conector**, junto a AutoCAD: une los AutoCAD abiertos en tu equipo al servicio.
3. **El puente**, que arranca Claude: lleva sus llamadas al servicio con tu sesión.

## Instalar en tu equipo

Hace falta Windows, AutoCAD o Civil 3D, Python 3.12 o posterior, y los repos `CEM_PythonExtended` y `CEM_CSharpExtended` en
su sitio junto a `CEM_IA`, con `CEM_CSharpExtended.SignIn` compilado.

```powershell
powershell -ExecutionPolicy Bypass -File setup_claude.ps1
```

Crea el `.venv`, instala las dependencias, copia la ventana de inicio de sesión a `%LOCALAPPDATA%\Cemengal\SignIn\`, deja el
acceso directo **CEM_AutocadMCP** en el menú Inicio y registra las tres entradas en Claude Desktop. Antes de tocar la
configuración de Claude enseña lo que va a cambiar y pregunta; guarda una copia al lado (`.bak-autocad`).

A mano, en el `.venv` de este repo:

```powershell
.venv\Scripts\python.exe -m pip install -e "..\..\CEM_PythonExtended\software_mcp[desktop]" -e ".[dev]"
```

`cem-mcp-service`, el núcleo común, no está en PyPI y por eso no se declara como dependencia. El conector, el puente, el servicio y
el modo sin cuenta son suyos; aquí está lo que es de AutoCAD: `tools.py` (herramientas y roles), `program.py` (cómo se
distingue un AutoCAD de otro) y `server.py` (lo que hace cada herramienta por COM).

## Usarlo

1. Abre AutoCAD con tu dibujo.
2. Abre **CEM_AutocadMCP** desde el menú Inicio y deja su ventana abierta. Si no hay sesión, se abre la ventana de inicio de
   sesión de CEM. Al cerrar el conector, tus AutoCAD dejan de ofrecerse.
3. En Claude, usa la entrada que toque:

| Entrada | Qué es | Cuenta |
|---|---|---|
| `cem-autocadmcp` | El servicio, por la VPN (`https://vpn.cemengal.app/autocad/mcp`) | La tuya: las herramientas de tu rol |
| `cem-autocadmcp-local` | Un servicio en este equipo (`http://localhost:7449/autocad/mcp`), para desarrollo | La tuya |
| `cem-autocadmcp-default` | El AutoCAD de este equipo, sin servicio ni conector | Ninguna: solo lectura |

Con varios AutoCAD abiertos, `autocad_sessions` los lista y `autocad_use_session` elige uno; una llamada nunca salta a otro.
Con **dos AutoCAD de la misma versión**, COM solo da el que se abrió primero: el segundo no se ofrece hasta que cierras aquel.
El conector lo dice en su ventana, y cada cambio dice a qué dibujo fue.

## Roles

| Rol | Herramientas |
|---|---|
| Lector | `get_drawing_info`, `get_entities`, `export_drawing`, `get_export_status`, `cancel_export` |
| Editor | Las de Lector y: `create_structure`, `create_line`, `create_circle`, `create_rectangle`, `create_text`, `create_arc`, `create_or_get_layer`, `set_current_layer`, `change_entity_color`, `zoom_extents`, `delete_entity_by_handle`, `delete_entities_by_handles`, `delete_entities_by_type`, `delete_entities_by_color`, `delete_entities_by_layer`, `delete_entities_by_type_and_color`, `delete_last_entities` |
| Admin | Las de Editor y: `delete_all_entities`, `undo_last_operation` |

El rol de cada herramienta está en `autocad_mcp/tools.py`, y `tests/test_roles.py` fija esta lista.

## Arrancar el servicio

En el servidor, desde Git Bash (`--stop` lo para; Ctrl-C también):

```bash
server/run_service.sh
```

Escucha solo en `127.0.0.1:7449` y sirve `/autocad/mcp` y `/autocad/connect`, que CEM_APIProxy publica por la VPN. No
necesita AutoCAD.

## Ajustes

Variables de entorno del proceso que habla con AutoCAD (el conector, o la entrada `default`):

| Variable | Qué fija | Por defecto |
|---|---|---|
| `ACAD_PROGID` | Una sola versión de AutoCAD, p. ej. `AutoCAD.Application.26` | todas |
| `ACAD_TOOL_BUDGET` | Segundos de un listado o un borrado masivo antes de parar y decir lo que queda | 40 |
| `ACAD_OP_DELAY` | Pausa tras cada operación, en segundos | 0.05 |
| `ACAD_EXPORT_MAX_ENTITIES`, `_MAX_SECONDS`, `_MAX_BYTES`, `_BLOCK_DEPTH`, `_BUSY_PATIENCE` | Los límites de `export_drawing` | `autocad_mcp/export.py` |

Los registros y las exportaciones van a `%TEMP%\Cemengal\AutocadMCP\`, que se limpia solo.

## Probar

```powershell
.venv\Scripts\python.exe -m pytest
```

La batería no necesita AutoCAD ni red. `live_test.py` es el banco con un AutoCAD de verdad, y se corre a mano.

## Origen y licencia

Parte de [autocad-mcp-server](https://github.com/thepiruthvirajan/autocad-mcp-server), de thepiruthvirajan; los cambios de
Cemengal van marcados con `# Cemengal`. Licencia Apache 2.0 ([LICENSE](LICENSE)). AutoCAD es una marca de Autodesk, Inc.,
que no respalda este proyecto ni está afiliada a él.

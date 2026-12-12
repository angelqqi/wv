# Mapa de la app (`wv-app`)

Para un ajuste: busque la fila, abra **solo** ese archivo y corra la prueba. Si agrega, mueve o parte un archivo, actualice esta tabla.

| Quiero cambiar... | Archivo | Funciones |
|---|---|---|
| Cómo se ordenan los avisos (servidor / archivos) | `avisos.py` | `separar`, `corto` |
| Arranque, menú principal, pendientes de Inicio | `app.py` | `main`, `inicio`, `pendientes` |
| Colores, qué color toma cada opción, etiquetas de las fichas | `tema.py` | `ESTILO`, `rol`, `ficha` |
| Pantalla, menús, formularios, confirmaciones | `ui.py` | `pantalla`, `menu`, `pedir_texto`, `confirmar`, `leer_texto` |
| Teclas de una pregunta (Esc, F5/Ctrl+R), inactividad | `preguntas.py` | `preguntar` |
| Qué lecturas se guardan y cuándo se olvidan | `cache.py` | `cacheada`, `limpiar`, `caducar` (cuáles: `@cache.cacheada` en `datos.py`) |
| Cómo se ejecuta un cambio y se muestra el error | `ui.py` | `cambiar`, `aplicar` |
| Entrega de claves, QR, copiar | `entrega.py` | `entregar`, `qr_texto`, `mostrar_fuera` |
| Usuarios: lista, alta, ficha, cuenta `adm-` | `usuarios.py` | `usuarios`, `alta`, `ficha`, `hacer`, `administracion` |
| Áreas y permisos de carpetas | `areas.py` | `areas`, `ficha`, `permisos`, `cambiar_area` |
| Integridad (revisar/aprobar) y accesos | `vigilancia.py` | `vigilancia`, `revisar`, `accesos` |
| Lista de ajustes de Servidor, resúmenes y textos «Cómo funciona» | `servidor/__init__.py` | `servidor`, `PANELES`, `AYUDAS` |
| Cómo se dibuja un panel de ajuste | `servidor/comun.py` | `panel`, `elegir_fila` |
| Internet, correo, horario y feriados | `servidor/acceso.py` | `internet`, `correo`, `horario` |
| Certificado de la VPN | `servidor/certificado.py` | `certificado`, `cert_hacer` |
| Red del servidor | `servidor/red.py` | `red` |
| Plazos y bloqueos | `servidor/seguridad.py` | `plazos`, `bloqueos` |
| Qué vigila AIDE | `servidor/integridad.py` | `aide` |
| Puntos de restauración e instalación | `servidor/sistema.py` | `restaurar`, `instalacion`, `cerrar_cuenta` |
| Qué se lee y qué se cambia en las herramientas `wv-*` | `datos.py` | `cambiar`, una función por lectura |
| Cómo se ejecuta una herramienta; cancelar con Ctrl+C | `llamadas.py` | `llamar`, `leer_con_plazo`, `ejecutar_hasta_el_final` |
| Tiempo límite de las lecturas | `constantes.py` | `PLAZO_LECTURA`, `PLAZO_COMPARAR` |
| Una sola app abierta; `--forzar` espera si hay un cambio o claves en pantalla | `candado.py` | `tomar`, `ocupado` |
| Ctrl+C fuera de las preguntas, cierre pedido (TERM) | `app.py` | `main`, `pedir_cierre` |
| Textos, reglas y plazos fijos | `constantes.py` | |
| Prueba sin servidor | `pruebas/probar.py` | herramientas falsas en `pruebas/bin/` |

Reglas:
- La app no valida lo que la herramienta `wv-*` ya valida.
- Todo cambio pasa por `ui.cambiar` (wv-vpn) o `ui.aplicar` (las demás); ambos acaban en `datos.cambiar`, que vacía la caché.
- Una pantalla de consulta usa `ui.pantalla(..., datos=True)` y `ui.menu(..., recarga=True)`, y hace `continue` si recibe `ui.RECARGAR`. Los formularios no.
- Antes de decidir algo delicado, leer con `.fresco`.
- Lo que solo consulta va con `ui.leer` (cancelable); lo que modifica, con `ui.cambiar` o `ui.aplicar` (no se cancela). `d.Cancelado` sube hasta `inicio`; donde salir perdería algo (entrega de claves) se atrapa antes.
- El instalador (`install/etapas/08-cuentas.sh`) copia `*.py` y `servidor/*.py`: otra carpeta nueva hay que agregarla ahí.

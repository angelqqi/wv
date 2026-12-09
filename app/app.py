#!/usr/bin/env python3
"""Watchtower Vault: app de administración (Textual) sobre las herramientas wv-*.
Cada pantalla lee con --json y cada cambio lo hace la herramienta; aquí no se valida nada que ella ya valide.

Estructura: esta clase solo orquesta (navegación, lectura de datos, llamadas, inactividad). Cada pantalla es una clase en `vistas/`
que atiende sus propios botones."""
import asyncio
import os
import subprocess
import sys
import tempfile
import time
from functools import partial

from textual.app import App, SystemCommand
from textual.binding import Binding
from textual.command import CommandPalette
from textual.css.query import NoMatches
from textual.dom import NoScreen
from textual.events import Key, MouseDown, MouseScrollDown, MouseScrollUp
from textual.theme import Theme
from textual.widgets import Footer, Static, TabbedContent, TabPane

import constantes as K
import datos as d
from entrega import Entrega
from paleta import Proveedor
from ventanas import Cargando, Confirmar, Texto
from vistas.areas import Areas
from vistas.base import Vista
from vistas.inicio import Inicio
from vistas.servidor import Servidor
from vistas.usuarios import Usuarios
from vistas.vigilancia import Vigilancia

INACTIVIDAD = K.INACTIVIDAD
VISTAS = K.VISTAS
AVISO_CIERRE = min(60, max(1, INACTIVIDAD // 4))   # segundos de aviso antes de cerrar por inactividad
PANTALLAS = {'inicio': Inicio, 'personas': Usuarios, 'areas': Areas, 'vigilancia': Vigilancia, 'servidor': Servidor}

TEMA = Theme(name='watchtower', primary='#5fb3d9', secondary='#7a8aa0', accent='#e0b050', warning='#e0b050',
             error='#e06c6c', success='#7fbf7f', background='#10141a', surface='#171d26', panel='#273140',
             foreground='#d8dee9', dark=True)

# clave de lectura -> (atributo donde queda, función que lee). Se leen en paralelo y solo lo que hace falta.
FUENTES = {'personas': ('lista', d.personas), 'roles': ('roles', d.roles), 'areas': ('areas', d.areas), 'claves': ('claves_vencen', d.claves),
           'revision': ('cambios', lambda: d.revision()[0]), 'internet': ('internet', d.internet), 'accesos': ('accesos', d.config_accesos),
           'feriados': ('feriados', d.feriados), 'certificado': ('certificado', d.certificado), 'red': ('red', d.red),
           'plazos': ('plazos', d.plazos), 'aide': ('aide', d.aide), 'instalacion': ('instalacion', d.instalacion),
           'restaurar': ('restaurar', d.puntos), 'bloqueos': ('bloqueos', d.bloqueos), 'eventos': ('eventos', None)}


class Watchtower(App):
    CSS_PATH = 'estilo.tcss'
    ENABLE_COMMAND_PALETTE = True
    COMMANDS = {Proveedor}                  # solo la nuestra: sin el comando de capturas de pantalla (ver paleta.py)
    HORIZONTAL_BREAKPOINTS = [(0, '-estrecho'), (K.ANCHO, '-ancho')]    # ancho: lista y detalle a la vez
    VERTICAL_BREAKPOINTS = [(0, '-bajo'), (30, '-alto')]
    BINDINGS = [Binding(str(i + 1), f'ir("{k}")', t, show=False) for i, (k, t) in enumerate(K.SECCIONES)] + [
        Binding('slash', 'buscar', 'Buscar'), Binding('question_mark', 'ayuda', 'Ayuda'), Binding('n', 'nueva', 'Nuevo usuario'),
        Binding('escape', 'atras', 'Atrás'), Binding('q', 'quit', 'Salir'), Binding('ctrl+c', 'quit', show=False),
        Binding('ctrl+p', 'command_palette', 'Paleta', key_display='Ctrl+P', priority=True)]

    def __init__(self):
        super().__init__()
        self.lista, self.claves_vencen, self.roles, self.areas, self.cambios, self.eventos = [], [], {}, {}, [], []
        self.internet, self.accesos, self.feriados, self.certificado, self.red, self.plazos, self.aide = {}, {}, {}, {}, {}, {}, {}
        self.instalacion, self.restaurar, self.bloqueos, self.persona_actual = {}, {}, {}, {}
        self.usuario = ''
        self.informe = (1, '', False)       # (días, usuario, solo fuera de horario) del informe de accesos
        self.cargadas, self.en_curso = set(), set()      # qué lecturas ya se hicieron / están en curso (el resto se lee al visitar la sección)
        self.cerrado = False
        self.tareas = self.leyendo = 0      # llamadas en curso (todas / solo lecturas)
        self.cargas, self.carga, self.carga_espera = 0, None, None   # pantalla de «Trabajando» (solo para cambios)
        self.ultimo_uso, self.avisado, self.buscando = time.monotonic(), False, False

    # ------------------------------------------------------------ estructura
    def compose(self):
        yield Static('Watchtower Vault', id='barra')
        with TabbedContent(initial='inicio', id='secciones'):
            for i, (k, t) in enumerate(K.SECCIONES):
                with TabPane(f'{i + 1} {t}', id=k):
                    yield PANTALLAS[k](id='v-' + k)
        yield Footer(compact=True, show_command_palette=False)

    def on_mount(self):
        self.register_theme(TEMA)
        self.theme = 'ansi-dark' if os.environ.get('WV_TEMA') == 'ansi' else 'watchtower'
        self.set_interval(1 if INACTIVIDAD < 60 else 15, self.revisar_inactividad)
        self.barra()
        self.lanzar(self.arrancar())

    async def arrancar(self):
        await self.asegurar('inicio')
        for retraso in (0.05, 0.2, 0.5):    # los avisos se montan un instante después de llegar los datos: el foco va a su primer botón, no a la barra de pestañas
            self.set_timer(retraso, partial(self.reenfocar, 'inicio', self.ultimo_uso))

    def get_system_commands(self, screen):
        yield SystemCommand('Salir', 'Cerrar la app', self.action_quit)

    def lanzar(self, corrutina, **opciones):
        """Lanza una tarea en segundo plano SIN que un error inesperado cierre la app (Textual la cierra por defecto, exit_on_error=True):
        el error se guarda en un archivo y se avisa con un mensaje; la app sigue."""
        return self.run_worker(self._protegida(corrutina), exit_on_error=False, **opciones)

    async def _protegida(self, corrutina):
        try:
            await corrutina
        except d.Cerrado:                  # cierre pedido por una señal mientras corría un cambio: salir
            self.cerrado = True
            self.exit()
        except Exception as e:             # CancelledError no es Exception: se deja pasar
            import traceback
            ruta = os.path.join(tempfile.gettempdir(), 'wv-errores.log')
            try:
                with open(ruta, 'a', encoding='utf-8') as f:
                    f.write(time.strftime('%F %T') + '\n' + traceback.format_exc() + '\n')
            except OSError:
                pass
            if isinstance(e, (NoScreen, NoMatches)) or not self.is_running:     # la pantalla ya cambió o se está cerrando: no hay nada que avisar
                return
            self.quitar_carga()
            self.notify(f'Error inesperado ({type(e).__name__}). Detalle en {ruta}', severity='error', timeout=10)

    @property
    def ocupado(self):
        return self.tareas > 0

    def tono(self, nombre):
        """Color del tema (para los textos coloreados de las tablas): así la app respeta el tema elegido."""
        color = self.get_css_variables().get(nombre, '#ffffff')
        if color.startswith('ansi_'):      # con el tema ansi, Textual da 'ansi_yellow' y Rich solo entiende 'yellow' (si no, MissingStyle y se cierra la app)
            color = color[5:]
        return color

    def seccion(self):
        return self.query_one('#secciones', TabbedContent).active

    def vista(self, seccion=None):
        return self.query_one('#v-' + (seccion or self.seccion()))

    # ------------------------------------------------------------ lectura de datos (en paralelo, solo lo necesario)
    def fuente(self, clave):
        return (lambda: d.informe_accesos(*self.informe)) if clave == 'eventos' else FUENTES[clave][1]

    async def cargar(self, *claves, avisar=True):
        """Lee varias cosas a la vez (cuesta lo que la más lenta, no la suma) y repinta. Lo que falla queda como estaba."""
        claves = list(dict.fromkeys(claves))
        if not claves:
            return
        self.tareas += 1
        self.leyendo += 1
        self.barra()
        try:
            res = await asyncio.gather(*[asyncio.to_thread(self.fuente(c)) for c in claves], return_exceptions=True)
        finally:
            self.tareas -= 1
            self.leyendo -= 1
            self.barra()
        error = None
        for c, r in zip(claves, res):
            if isinstance(r, d.Fallo):
                error = error or r
            elif isinstance(r, BaseException):
                raise r
            else:
                setattr(self, FUENTES[c][0], r)
                self.cargadas.add(c)
        self.pintar()
        if error is not None and avisar:
            self.quitar_carga()
            await self.push_screen_wait(Texto('No se pudo leer', str(error)))

    async def recargar(self, *claves):
        await self.cargar(*claves)

    async def refrescar(self):
        """Vuelve a leer todo lo que ya se había leído (Inicio siempre)."""
        await self.cargar(*self.cargadas, *K.CLAVES_SECCION['inicio'])

    async def asegurar(self, seccion):
        """Lee lo que una sección necesita la primera vez que se visita; mientras, solo esa sección muestra el indicador de carga."""
        faltan = [c for c in K.CLAVES_SECCION[seccion] if c not in self.cargadas and c not in self.en_curso]
        if not faltan:
            return
        self.en_curso.update(faltan)       # dos avisos seguidos de «sección activa» no deben leer lo mismo dos veces
        vista = self.vista(seccion)
        vista.loading = True
        try:
            await self.cargar(*faltan)
        finally:
            self.en_curso.difference_update(faltan)
            vista.loading = False

    def pintar(self):
        vistas = [self.vista(k) for k in PANTALLAS]
        if not all(v.is_attached for v in vistas):     # la app se está cerrando
            return
        if not all(v.is_mounted for v in vistas):      # los datos llegaron antes de que terminara de armarse la pantalla
            self.call_after_refresh(self.pintar)
            return
        for v in vistas:
            v.pintar()

    # ------------------------------------------------------------ llamadas fuera del hilo de la interfaz
    def empezar_carga(self):
        """Cuenta un cambio en curso. Si dura más de 0,3 s sale la pantalla «Trabajando» que bloquea la interfaz (los rápidos no parpadean)."""
        self.cargas += 1
        if self.carga is None and self.carga_espera is None:
            self.carga_espera = self.set_timer(0.3, self.mostrar_carga)

    def terminar_carga(self):
        self.cargas -= 1
        if self.cargas <= 0:
            self.cargas = 0
            self.quitar_carga()

    def mostrar_carga(self):
        self.carga_espera = None
        if self.cargas and self.carga is None:
            self.carga = Cargando()
            self.push_screen(self.carga)

    def quitar_carga(self):
        """Quita la pantalla de carga (y su espera). Antes de abrir un aviso hay que llamarla: si no, el aviso quedaría debajo."""
        if self.carga_espera is not None:
            self.carga_espera.stop()
            self.carga_espera = None
        if self.carga is not None:
            if self.screen is self.carga:
                self.carga.dismiss(None)
            self.carga = None

    async def pedir(self, fn, *args, cambio=False, mostrar=True, **kw):
        """Ejecuta fn(*args) sin congelar la pantalla. Un cambio (cambio=True) bloquea la interfaz con «Trabajando»; una lectura no.
        Devuelve su resultado, o None tras mostrar el error."""
        self.tareas += 1
        self.barra()
        if cambio:
            self.empezar_carga()
        error = None
        try:
            return await asyncio.to_thread(fn, *args, **kw)
        except d.Fallo as e:
            error = e
        finally:
            self.tareas -= 1
            if cambio:
                self.terminar_carga()
            self.barra()
        if not mostrar:
            return error
        self.quitar_carga()
        await self.push_screen_wait(Texto('No se hizo el cambio' if cambio else 'No se pudo leer', str(error)))

    def barra(self):
        estado = '⟳ Trabajando…' if self.cargas else ('⟳ Actualizando…' if self.tareas else '')
        try:
            nombre = dict(K.SECCIONES).get(self.seccion(), '')
            self.query_one('#barra', Static).update(f'[b]Watchtower Vault[/]  ·  {nombre}  [dim]{estado}[/]')
        except Exception:      # aún no está montada la pantalla
            pass

    async def cambiar(self, usuario, *args, stdin='', quien='', forzar=None):
        """Ejecuta un cambio. Si la herramienta lo protege (--force), una segunda confirmación escribiendo el usuario
        (o la palabra de `forzar` = (título, aviso, palabra), para órdenes que no son de un usuario)."""
        r = await self.pedir(d.cambiar, *args, stdin=stdin, cambio=True, mostrar=False)
        if isinstance(r, d.Fallo) and r.forzable:
            titulo, aviso, palabra = forzar or ('Protección del servidor', 'Si sigue, puede dejar al servidor sin quien lo administre.', usuario)
            if not await self.push_screen_wait(Confirmar(
                    titulo, f'{r}\n\n{aviso}', escribir=palabra, aceptar='Hacerlo de todos modos',
                    persona=None if forzar else quien or usuario)):
                return None
            r = await self.pedir(d.cambiar, *args, '--force', stdin=stdin, cambio=True, mostrar=False)
        if isinstance(r, d.Fallo):
            await self.push_screen_wait(Texto('No se hizo el cambio', str(r)))
            return None
        if r is None:
            return None
        await self.entregar(usuario, r.get('secretos', {}))
        if args[0] == 'del':
            self.lista = [x for x in self.lista if x['usuario'] != usuario]
        await self.recargar(*K.RECARGA_VPN.get(args[0], K.RECARGA_VPN_DEFECTO))
        if usuario and usuario == self.usuario and usuario in {x['usuario'] for x in self.lista}:
            await self.query_one(Usuarios).pintar_ficha()      # la ficha abierta muestra lo nuevo
        return r

    async def aplicar(self, herramienta, *args, stdin='', json_=True, aviso=''):
        """Un cambio de otra herramienta (aide, access, internet): ejecutar, avisar y volver a leer solo lo que toca."""
        r = await self.pedir(d.cambiar, *args, stdin=stdin, herramienta=herramienta, json_=json_, cambio=True)
        if r is not None:
            if aviso:
                self.notify(aviso)
            await self.recargar(*K.RECARGA_HERRAMIENTA.get(herramienta, ()))
        return r

    async def entregar(self, usuario, secretos):
        """Claves y QR dentro de la app, una sola vez. Sin secretos no hay nada que mostrar."""
        if not secretos:
            return self.notify('Listo.')
        lineas = [f'{K.ETIQUETAS[k]}: {v}' for k, v in secretos.items() if k in K.ETIQUETAS]
        perfil = secretos.get('perfil_vpn', '')
        qr = None
        if 'otp_url' in secretos:
            qr = await self.pedir(d.qr, secretos['otp_url'])
        while await self.push_screen_wait(Entrega(usuario, lineas, qr, perfil)) == 'consola':
            with self.suspend():
                print('\n'.join(lineas + ([f'Código del teléfono: {secretos["otp_url"]}'] if 'otp_url' in secretos else [])
                                + (['', f'--- {usuario}.ovpn ---', perfil.rstrip('\n'), '--- fin ---'] if perfil else [])))
                input('\nEnter para volver a la app. ')
                os.system('clear')

    # ------------------------------------------------------------ inactividad
    async def on_event(self, event):
        if isinstance(event, (Key, MouseDown, MouseScrollDown, MouseScrollUp)):    # leer con la rueda del ratón también es usar la app
            self.ultimo_uso = time.monotonic()
            self.avisado = False
        await super().on_event(event)

    def revisar_inactividad(self):
        if self.ocupado:
            return
        ocioso = time.monotonic() - self.ultimo_uso
        if ocioso > INACTIVIDAD:
            self.exit(message=f'La app se cerró tras {max(1, INACTIVIDAD // 60)} minutos sin uso.')
        elif ocioso > INACTIVIDAD - AVISO_CIERRE and not self.avisado:
            self.avisado = True
            self.notify(f'La app se cerrará en {AVISO_CIERRE} segundos por falta de uso. Pulse cualquier tecla para seguir.',
                        severity='warning', timeout=AVISO_CIERRE)

    # ------------------------------------------------------------ navegación
    def action_ir(self, vista):
        """Va a una sección o a un panel (los nombres antiguos: 'ficha', 's-red'... siguen valiendo)."""
        tabs = self.query_one('#secciones', TabbedContent)
        if tabs.active != VISTAS[vista]:
            self.set_focus(None)     # si el foco queda en lo que se oculta, Textual lo pasa al primer campo de la pestaña nueva (el buscador)
        tabs.active = VISTAS[vista]
        if vista == 'ficha':
            u = self.query_one(Usuarios)
            u.ver_detalle()
            u.pintar_tabla()                # el cursor de la lista pasa a esa persona
            u._pedir_foco = True
            self.lanzar(u.pintar_ficha(), exclusive=True, group='ficha')
        elif vista == 'servidor':
            self.query_one(Servidor).ver_lista()
        elif vista.startswith('s-'):
            self.query_one(Servidor).mostrar(vista[2:])
        elif vista in ('personas', 'areas'):
            self.vista(vista).ver_lista()
        self.call_after_refresh(self.enfocar_seccion, VISTAS[vista])
        for retraso in (0.06, 0.25, 0.6):    # Textual a veces procesa tarde el «oculto» de la pestaña vieja y suelta el foco: se reintenta
            self.set_timer(retraso, partial(self.reenfocar, VISTAS[vista], self.ultimo_uso))
        self.barra()
        self.refresh_bindings()

    ir_a = action_ir

    def enfocar_seccion(self, seccion=None, reintento=False):
        try:
            if seccion is None or seccion == self.seccion():
                v = self.vista(seccion)
                v.enfocar()
                if not reintento and hasattr(v, 'alinear'):
                    v.alinear()
        except (NoScreen, NoMatches):      # corre desde temporizadores: si el usuario ya cambió de pestaña o la pantalla cambió, no hay nada que enfocar
            pass

    def reenfocar(self, seccion, desde):
        """Segundo intento de poner el foco: solo si no se tocó nada desde entonces, no se está buscando y no hay una ventana encima."""
        if self.buscando or self.ultimo_uso != desde or len(self.screen_stack) > 1:
            return
        self.enfocar_seccion(seccion, reintento=True)

    def on_tabbed_content_tab_activated(self, e):
        if e.tabbed_content.id == 'secciones':      # también al hacer clic en una pestaña: se lee lo que falte de esa sección
            self.lanzar(self.asegurar(e.pane.id))
            self.barra()                            # (el foco no se mueve aquí: con las flechas sobre las pestañas debe quedarse en ellas)
            self.refresh_bindings()

    def abrir_ficha(self, usuario):
        self.usuario = usuario
        self.action_ir('ficha')

    def check_action(self, accion, parametros):
        """El pie solo muestra las teclas que valen en la pantalla actual."""
        if accion in ('buscar', 'nueva'):
            return self.seccion() == 'personas'
        if accion == 'atras':
            return self.vista().puede_atras()
        return True

    def action_atras(self):
        self.vista().atras()
        self.refresh_bindings()

    def action_command_palette(self):
        if self.use_command_palette and not CommandPalette.is_open(self):
            self.push_screen(CommandPalette(id='--command-palette', placeholder='Escriba para buscar una pantalla o un usuario…'))

    def action_ayuda(self):
        self.lanzar(self.mostrar_ayuda())

    async def mostrar_ayuda(self):
        await self.push_screen_wait(Texto('Ayuda', K.AYUDA))

    def action_buscar(self):
        self.buscando = True       # mientras tanto, los reintentos de foco de action_ir no le quitan el buscador
        self.action_ir('personas')
        self.set_timer(0.12, lambda: self.query_one('#filtro').focus())    # después del foco que action_ir pone en la tabla
        self.set_timer(1.0, lambda: setattr(self, 'buscando', False))

    def action_nueva(self):
        self.lanzar(self.query_one(Usuarios).alta())

    def on_resize(self, event):
        try:
            self.call_after_refresh(self.query_one(Usuarios).pintar_tabla)    # la lista cambia de columnas según el ancho
        except Exception:
            pass

    # ------------------------------------------------------------ acciones: cada pantalla atiende las suyas
    async def hacer(self, accion):
        for v in self.query(Vista):
            if v.maneja(accion):
                return await v.hacer(accion)

    async def pintar_ficha(self):
        await self.query_one(Usuarios).pintar_ficha()

    async def alta(self):
        await self.query_one(Usuarios).alta()

    def boton(self, nombre):
        return next(b for b in self.query('Button') if b.name == nombre)


def main():
    if os.geteuid() != 0:
        sys.exit('ERROR: ejecutar con sudo')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.exit('ERROR: se necesita una terminal')
    tam = os.get_terminal_size()
    if tam.columns < 80 or tam.lines < 24:
        sys.exit(f'ERROR: la terminal debe ser de 80x24 o más (ahora {tam.columns}x{tam.lines})')
    try:
        # El ratón va activo (clic en botones y filas). Para seleccionar y copiar texto con el ratón, mantener Mayús
        # (en la mayoría de las terminales); `wv-app --sin-raton` lo apaga y deja la selección normal de la terminal.
        Watchtower().run(mouse='--sin-raton' not in sys.argv[1:])
    except d.Cerrado:
        sys.exit(1)
    subprocess.run(['stty', 'sane'], check=False)
    os.system('clear')


if __name__ == '__main__':
    main()

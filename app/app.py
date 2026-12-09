#!/usr/bin/env python3
"""Watchtower Vault: app de administración (Textual) sobre las herramientas wv-*.
Cada pantalla lee con --json y cada cambio lo hace la herramienta; aquí no se valida nada que ella ya valide."""
import asyncio
import os
import re
import subprocess
import sys
import tempfile
import time

from rich.markup import escape
from rich.text import Text
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Key, MouseDown
from textual.theme import Theme
from textual.widgets import ContentSwitcher, DataTable, Footer, Input, Static

import datos as d
from entrega import Entrega
from ventanas import Campo, Cargando, Confirmar, Elegir, Formulario, Texto, boton

PLAZO_RED = 5  # minutos que da wv-setip para confirmar antes de deshacer el cambio
INACTIVIDAD = 600  # segundos sin tocar nada antes de cerrar la app
SECCIONES = [('inicio', 'Inicio'), ('personas', 'Usuarios'), ('areas', 'Áreas y carpetas'), ('vigilancia', 'Vigilancia'),
             ('servidor', 'Servidor')]
# vista -> sección del menú que queda marcada
VISTAS = {**{k: k for k, _ in SECCIONES}, 'ficha': 'personas', 's-internet': 'servidor', 's-correo': 'servidor',
          's-horario': 'servidor', 's-certificado': 'servidor', 's-red': 'servidor', 's-plazos': 'servidor', 's-aide': 'servidor',
          's-restaurar': 'servidor', 's-instalacion': 'servidor', 's-bloqueos': 'servidor'}
JAULAS = {'wv-openvpn': 'la VPN', 'sshd': 'SSH', 'webmin-auth': 'el panel web'}
ORIGEN = {'ssh': 'SSH', 'console': 'Consola', 'webmin': 'Webmin', 'vpn': 'VPN', 'samba': 'Carpetas'}
DIAS = {'lun': 'lunes', 'mar': 'martes', 'mie': 'miércoles', 'jue': 'jueves', 'vie': 'viernes', 'sab': 'sábado', 'dom': 'domingo'}
QUE_ES = ('Una «foto» de los archivos importantes del servidor (configuración, programas, reglas). Cada día se compara con la foto '
          'guardada. Si algo cambió, aquí se lo mostramos.\n\nSi los cambios los hizo usted o su equipo (una actualización, un ajuste), '
          'apruébelos y la foto se renueva. Si no los reconoce, no los apruebe: alguien pudo modificar el servidor.')
AYUDA = ('Teclas\n'
         '  1 a 5        cambiar de sección (Inicio, Usuarios, Áreas y carpetas, Vigilancia, Servidor)\n'
         '  Tab          pasar al botón siguiente (Mayús+Tab, al anterior); Enter lo pulsa\n'
         '  Flechas      moverse en las tablas; Enter abre la fila elegida\n'
         '  /            buscar un usuario por nombre o área\n'
         '  n            nuevo usuario\n'
         '  Esc          volver (desde una ficha o una ventana)\n'
         '  q            salir\n'
         '  Ratón        clic en botones y filas; las claves traen botón Copiar; otro texto, con Mayús\n\n'
         'Cómo trabaja la app\n'
         '  • Cada cambio pide confirmación; lo delicado exige escribir una palabra (el nombre, CAMBIAR, CERRAR...).\n'
         '  • Lo que valida y registra es el servidor, no la app: si algo no corresponde, la herramienta dice por qué.\n'
         '  • Las claves y los códigos QR se muestran una sola vez; no se pueden volver a ver.\n'
         '  • Si pasan 10 minutos sin tocar nada, la app se cierra sola.\n'
         '  • En Inicio aparece lo que está pendiente, con su botón.')
ROL_ADMIN = 'sistemas'  # el rol que puede tener cuenta de administración (adm-…); el mismo ADMIN_ROLE de wv-vpn
FIJOS = (ROL_ADMIN, 'direccion')  # roles con acceso remoto siempre; el resto son áreas de la empresa
USUARIO = re.compile(r'[a-z][a-z0-9]{2,19}')
CORREO = re.compile(r'[^@\s]+@[^@\s]+\.[^@\s]+')
ETIQUETAS = {'clave_samba': 'Clave de carpetas', 'clave_vpn': 'Clave VPN', 'clave_admin': 'Clave de administración'}

TEMA = Theme(name='watchtower', primary='#5fb3d9', secondary='#7a8aa0', accent='#e0b050', warning='#e0b050',
             error='#e06c6c', success='#7fbf7f', background='#10141a', surface='#171d26', panel='#273140',
             foreground='#d8dee9', dark=True)


def fila(rotulo, *botones):
    rot = [Static(rotulo, classes='rotulo')] if rotulo.strip() else []
    return Horizontal(*rot, *[boton(*b) for b in botones], classes='fila')


def bloque(ident, *hijos, titulo=None):
    caja = Vertical(*hijos, id=ident, classes='grupo' + (' panel' if titulo else ''))
    if titulo:
        caja.border_title = titulo
    return caja


class Watchtower(App):
    CSS_PATH = 'estilo.tcss'
    ENABLE_COMMAND_PALETTE = False  # evita guardar capturas con claves en pantalla
    BINDINGS = [Binding(str(i + 1), f'ir("{k}")', t, show=False) for i, (k, t) in enumerate(SECCIONES)] + [
        Binding('slash', 'buscar', 'Buscar'), Binding('question_mark', 'ayuda', 'Ayuda'), Binding('n', 'nueva', 'Nuevo usuario'),
        Binding('escape', 'atras', 'Atrás'), Binding('q', 'quit', 'Salir'), Binding('ctrl+c', 'quit', show=False)]

    def __init__(self):
        super().__init__()
        self.lista, self.claves_vencen, self.roles, self.areas = [], [], {}, {}
        self.cambios = []
        self.usuario = ''
        self.internet, self.accesos, self.feriados, self.certificado, self.red, self.plazos, self.aide = {}, {}, {}, {}, {}, {}, {}
        self.instalacion, self.restaurar, self.bloqueos = {}, {}, {}
        self.ocupado = False
        self.cargas, self.carga, self.carga_espera = 0, None, None   # pantalla de «Trabajando» (ver empezar_carga)
        self.ultimo_uso = time.monotonic()

    # ------------------------------------------------------------ estructura
    def compose(self):
        yield Static('Watchtower Vault', id='barra')
        yield Horizontal(*[boton(f'{i + 1} {t}', f'ir-{k}') for i, (k, t) in enumerate(SECCIONES)], id='nav')
        with ContentSwitcher(initial='inicio'):
            for vista in VISTAS:
                with VerticalScroll(id=vista, classes='pagina'):
                    yield from getattr(self, 'v_' + vista.replace('-', '_'))()
        yield Footer()

    def v_inicio(self):
        yield Static(id='resumen', classes='resumen')
        yield Static('Pendiente', classes='bloque')
        yield Vertical(id='pendientes')
        yield Horizontal(bloque('i-cambios', fila('', ('Revisar cambios', 'ir-vigilancia', 'primary'))),
                         bloque('i-cuenta', fila('', ('Cerrar la cuenta de instalación', 'instalacion-cerrar', 'primary'), ('¿Por qué?', 'ir-s-instalacion'))),
                         id='inicio-acciones')

    def v_personas(self):
        yield Static('Usuarios', classes='titulo-pagina')
        yield Input(placeholder='Buscar por usuario o área   ( / )', id='filtro', compact=True)
        yield fila('', ('Nuevo usuario', 'nueva', 'primary'))
        yield DataTable(id='tabla-personas', zebra_stripes=True)
        yield Static('Enter o clic abre la ficha', classes='nota')

    def v_areas(self):
        yield Static('Áreas y carpetas', classes='titulo-pagina')
        yield Static('Cada área tiene su carpeta compartida. Dirección puede leer las que usted autorice.', classes='nota')
        yield fila('', ('Nueva área', 'area-nueva', 'primary'), ('Reponer carpetas', 'carpetas-sync'))
        yield DataTable(id='tabla-areas', zebra_stripes=True)
        yield fila('Elegida', ('Cambiar quién la lee', 'area-cambiar'), ('Eliminar área', 'area-eliminar'))
        yield Static('Eliminar un área guarda sus archivos en la carpeta de archivo; no se borran.', classes='nota')

    def v_vigilancia(self):
        yield Horizontal(boton('Cambios en archivos', 'pestana-cambios'), boton('Accesos', 'pestana-accesos'),
                         classes='fila despues', id='pestanas')
        yield bloque('p-cambios', Static(id='cambios', classes='despues'),
                     fila('', ('Revisar y aprobar', 'revisar', 'primary'), ('Comparar ahora', 'comparar'), ('¿Qué es esto?', 'que-es')))
        yield bloque('p-accesos', DataTable(id='tabla-eventos', zebra_stripes=True),
                     Static('* fuera de horario', classes='nota'),
                     fila('Informe', ('Hoy', 'informe-1'), ('7 días', 'informe-7'), ('30 días', 'informe-30'),
                          ('Fuera de hora', 'informe-fuera'), ('Usuario', 'informe-persona')))

    def v_servidor(self):
        yield Static('Servidor', classes='titulo-pagina')
        yield Static('Elija un ajuste para verlo o cambiarlo.', classes='nota despues')
        for k, nombre in (('internet', 'Acceso desde internet'), ('correo', 'Correo de avisos'), ('horario', 'Horario y feriados'),
                           ('certificado', 'Certificado de la VPN'), ('red', 'Red del servidor'), ('plazos', 'Plazos de vencimiento'), ('bloqueos', 'Bloqueos'), ('aide', 'Integridad de archivos'),
                          ('restaurar', 'Puntos de restauración'), ('instalacion', 'Instalación')):
            yield Horizontal(Static(nombre, classes='col-nombre'), Static(id=f'r-{k}', classes='col-valor'),
                             boton('Abrir ›', f'ir-s-{k}'), classes='ajuste')

    def v_s_internet(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Acceso desde internet (teletrabajo)', classes='titulo-pagina')
        yield Static('Apagado, la VPN solo se usa desde la oficina. Encendido, los usuarios con VPN también entran\n'
                     'desde su casa o el celular. SSH, el panel web y las carpetas siguen cerrados a internet.', classes='nota despues')
        yield Static(id='internet', classes='despues')
        yield bloque('int-apagado', fila(' ', ('Activar', 'internet-activar', 'primary')))
        yield bloque('int-activo', fila(' ', ('Cambiar', 'internet-activar'), ('Actualizar ahora', 'internet-actualizar'),
                                        ('Apagar', 'internet-apagar', 'error')))
        yield Static('[b]Antes de activar[/]\nEn el router: reenviar el puerto UDP 1194 a la IP del servidor.\n'
                     'Con un nombre de dominio, el servidor avisa su IP al DNS cada 5 minutos (URL de actualización del servicio DNS).\n'
                     'Con IP fija no hace falta URL.', classes='nota')

    def v_s_correo(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Correo de avisos', classes='titulo-pagina')
        yield Static(id='correo', classes='despues')
        yield fila('', ('Configurar', 'correo'), ('Contraseña', 'correo-clave'), ('Enviar prueba', 'correo-prueba'))

    def v_s_certificado(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Certificado de la VPN', classes='titulo-pagina')
        yield Static('Es la «cédula» con la que el servidor se identifica ante los celulares y computadores. Vence cada cierto tiempo; '
                     'para renovarlo sin cortar a nadie se prepara uno nuevo, se entrega a cada usuario y recién entonces se cambia.',
                     classes='nota despues')
        yield Static(id='cert', classes='despues')
        yield bloque('cert-nada', fila(' ', ('Preparar certificado nuevo', 'cert-preparar', 'primary')))
        yield bloque('cert-siguiente', fila(' ', ('Marcar entregado', 'cert-entregado'), ('Cambiar ahora', 'cert-cambiar', 'primary'),
                                            ('Descartar', 'cert-descartar', 'error')))
        yield bloque('cert-anterior', fila(' ', ('Cerrar el cambio', 'cert-cerrar', 'primary'), ('Deshacer el cambio', 'cert-deshacer', 'error')))
        yield Static(id='cert-ayuda', classes='nota')

    def v_s_red(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Red del servidor', classes='titulo-pagina')
        yield Static('Dirección fija del servidor en la oficina, router y DNS. Tras un cambio se puede entrar solo desde la red nueva. '
                     'Es el ajuste más delicado: un dato mal puesto deja al servidor fuera de alcance.', classes='nota despues')
        yield Static(id='red', classes='despues')
        yield bloque('red-normal', fila(' ', ('Cambiar la red', 'red-cambiar', 'primary')))
        yield bloque('red-pendiente', fila(' ', ('Confirmar el cambio', 'red-confirmar', 'primary')))
        yield Static(id='red-ayuda', classes='nota')

    def v_s_plazos(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Plazos de vencimiento', classes='titulo-pagina')
        yield Static('Cuánto dura una clave y cuánto antes se avisa que va a vencer (en Inicio y, si está encendido, por correo). '
                     'Lo mismo para el certificado de la VPN. Los cambios valen desde ya para las cuentas existentes.', classes='nota despues')
        yield Static(id='plazos', classes='despues')
        yield fila('', ('Cambiar plazos', 'plazos-cambiar', 'primary'))

    def v_s_bloqueos(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Bloqueos', classes='titulo-pagina')
        yield Static('Después de varios intentos fallidos el servidor bloquea la dirección IP de quien lo intentó (1 hora) o la cuenta de '
                     'administración (15 minutos). Es una protección: levante un bloqueo solo si sabe que fue un error de una persona '
                     'conocida. Los bloqueos se levantan solos al cumplirse el plazo.', classes='nota despues')
        yield Static(id='bloqueos', classes='despues')
        yield DataTable(id='tabla-bloqueos', zebra_stripes=True)
        yield fila('', ('Desbloquear', 'bloqueos-desbloquear', 'primary'), ('Actualizar', 'bloqueos-actualizar'))

    def v_s_aide(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Integridad de archivos: qué se vigila', classes='titulo-pagina')
        yield Static('Cada día se compara el servidor con una «foto». Aquí se elige qué grupos de archivos entran en la comparación. '
                     'Tras cambiar lo vigilado hay que aprobar la foto nueva en Vigilancia.', classes='nota despues')
        yield Static(id='aide', classes='despues')
        yield DataTable(id='tabla-grupos', zebra_stripes=True)
        yield fila('Grupo', ('Activar / apagar', 'aide-grupo', 'primary'), ('Ver rutas', 'aide-rutas'), ('Agregar ruta', 'aide-ruta-mas'),
                   ('Quitar ruta', 'aide-ruta-menos'))
        yield fila('Otros', ('Exclusiones', 'aide-excl'), ('Hora y comparación', 'aide-hora'), ('Historial', 'aide-historial'))

    def v_s_restaurar(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Puntos de restauración', classes='titulo-pagina')
        yield Static('Una copia de la configuración del servidor (red, cortafuegos, Samba, VPN, SSH, áreas...), no de los archivos de las '
                     'personas. Cree un punto antes de un cambio delicado; si algo sale mal, restáurelo. Antes de restaurar se guarda otro punto, '
                     'así que también se puede deshacer. Las cuentas y claves de las personas no se tocan.', classes='nota despues')
        yield Static(id='restaurar', classes='despues')
        yield DataTable(id='tabla-puntos', zebra_stripes=True)
        yield fila('', ('Crear punto', 'restaurar-crear', 'primary'), ('Restaurar', 'restaurar-restaurar'), ('Quitar', 'restaurar-quitar'), ('Historial', 'restaurar-historial'))

    def v_s_instalacion(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Instalación del servidor', classes='titulo-pagina')
        yield Static('Las etapas con las que se instaló y endureció el servidor. Aquí solo se consultan: si una etapa debe repetirse, '
                     'se hace desde la consola del servidor con «sudo wv-install» (la guía de instalación explica cómo).', classes='nota despues')
        yield DataTable(id='tabla-etapas', zebra_stripes=True)
        yield Static(id='cuenta-inicial', classes='despues')
        yield bloque('inst-cuenta', fila('', ('Cerrar la cuenta de instalación', 'instalacion-cerrar', 'primary')))

    def v_s_horario(self):
        yield fila('', ('‹ Servidor', 'ir-servidor'))
        yield Static('Horario laboral', classes='titulo-pagina')
        yield Static('Los accesos fuera de este horario se avisan.', classes='nota')
        yield Static(id='horario', classes='despues')
        yield fila('', ('Cambiar horario', 'horario'))
        yield Static('Feriados', classes='bloque')
        yield DataTable(id='tabla-feriados')
        yield fila('', ('Agregar', 'feriado-mas'), ('Quitar elegido', 'feriado-menos'))

    def v_ficha(self):
        yield fila('', ('‹ Usuarios', 'ir-personas'))
        yield Static(id='ficha-nombre', classes='persona')
        yield Static(id='ficha-datos', classes='despues')
        yield bloque('f-remoto', Static(id='est-remoto'),
                     bloque('remoto-si', fila('', ('Nueva clave VPN', 'clave-vpn'), ('Nuevo QR', 'otp'), ('Perfil VPN', 'perfil'), ('Quitar acceso remoto', 'remoto-quitar'))),
                     bloque('remoto-no', fila('', ('Dar acceso remoto', 'remoto-dar'))), titulo='Acceso remoto')
        yield bloque('f-carpetas', Static('Clave para entrar a las carpetas compartidas.', classes='nota'),
                     fila('', ('Nueva clave', 'clave-samba')), titulo='Carpetas')
        yield bloque('f-cuenta', fila('', ('Editar datos', 'editar'), ('Cambiar de área', 'cambiar-area')), titulo='Cuenta')
        yield bloque('f-admin', Static(id='est-admin'),
                     bloque('admin-no', fila('', ('Crear cuenta de administración', 'admin-crear'))),
                     bloque('admin-si', fila('', ('Nueva clave de administración', 'admin-clave'), ('Eliminar la cuenta', 'admin-eliminar'))),
                     titulo='Administración')
        yield bloque('f-apagada', Static('Este usuario no puede entrar a la VPN ni a las carpetas.'),
                     fila('', ('Devolver acceso', 'habilitar', 'primary')), titulo='Sin acceso')
        yield bloque('f-delicado', Static('Quitar el acceso, renovar el perfil VPN o eliminar al usuario.', classes='nota'),
                     fila('', ('Quitar acceso', 'deshabilitar'), ('Más opciones', 'mas')), titulo='Zona delicada')

    def on_mount(self):
        self.register_theme(TEMA)
        self.theme = 'watchtower'
        t = self.query_one('#tabla-personas', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Usuario', 'Área', 'Acceso remoto', 'Situación', 'Clave vence')
        t = self.query_one('#tabla-areas', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Área', 'Usuarios', 'Dirección puede leer')
        t = self.query_one('#tabla-grupos', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Vigilado', 'Grupo', 'Rutas')
        t = self.query_one('#tabla-etapas', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Etapa', 'Qué hace', 'Estado')
        t = self.query_one('#tabla-bloqueos', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Qué', 'Quién', 'Detalle')
        t = self.query_one('#tabla-puntos', DataTable)
        t.cursor_type = 'row'
        t.add_columns('Fecha', 'Tipo', 'Archivos', 'Tamaño', 'Quién', 'Nota')
        for ident, cols in (('tabla-eventos', ('Fecha', 'Hora', 'Origen', 'Usuario', 'Desde', 'Resultado')),
                            ('tabla-feriados', ('Fecha', 'Feriado'))):
            t = self.query_one(f'#{ident}', DataTable)
            t.cursor_type = 'row'
            t.add_columns(*cols)
        self.pestana = 'cambios'
        self.informe = (1, '', False)
        self.set_interval(15, self.revisar_inactividad)
        self.action_ir('inicio')
        self.run_worker(self.refrescar())

    # ------------------------------------------------------------ llamadas fuera del hilo de la interfaz
    def empezar_carga(self):
        """Cuenta una tarea en curso. Si dura más de 0,3 s sale la pantalla de carga que bloquea la interfaz (las rápidas no parpadean)."""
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
        """Ejecuta fn(*args) sin congelar la pantalla. Devuelve su resultado, o None tras mostrar el error."""
        self.ocupado = True
        self.barra('[b]Trabajando…[/]')
        self.empezar_carga()
        error = None
        try:
            return await asyncio.to_thread(fn, *args, **kw)
        except d.Fallo as e:
            error = e
        finally:
            self.ocupado = False
            self.terminar_carga()
            self.barra()
        if not mostrar:
            return error
        self.quitar_carga()
        await self.push_screen_wait(Texto('No se hizo el cambio' if cambio else 'No se pudo leer', str(error)))

    def barra(self, estado=''):
        nombre = dict(SECCIONES).get(VISTAS.get(self.query_one(ContentSwitcher).current, 'inicio'), '')
        self.query_one('#barra', Static).update(f'[b]Watchtower Vault[/]  ·  {nombre}  [dim]{estado}[/]')

    async def refrescar(self):
        self.empezar_carga()    # una sola pantalla de carga para todas las lecturas seguidas (sin parpadeos entre ellas)
        try:
            await self.leer_todo()
        finally:
            self.terminar_carga()

    async def leer_todo(self):
        lista = await self.pedir(d.personas)
        if lista is None:
            return
        self.lista = lista
        self.roles = await self.pedir(d.roles) or self.roles
        self.areas = await self.pedir(d.areas) or {}
        self.claves_vencen = await self.pedir(d.claves) or []
        problemas, _avisos, _ = await self.pedir(d.revision) or ([], [], False)
        self.cambios = problemas
        self.internet = await self.pedir(d.internet) or self.internet
        self.accesos = await self.pedir(d.config_accesos) or self.accesos
        self.feriados = await self.pedir(d.feriados) or self.feriados
        self.certificado = await self.pedir(d.certificado) or self.certificado
        self.red = await self.pedir(d.red) or self.red
        self.plazos = await self.pedir(d.plazos) or self.plazos
        self.aide = await self.pedir(d.aide) or self.aide
        self.instalacion = await self.pedir(d.instalacion) or self.instalacion
        self.restaurar = await self.pedir(d.puntos) or self.restaurar
        self.bloqueos = await self.pedir(d.bloqueos) or self.bloqueos
        self.eventos = await self.pedir(d.informe_accesos, *self.informe) or []
        self.pintar()

    # ------------------------------------------------------------ inactividad
    async def on_event(self, event):
        if isinstance(event, (Key, MouseDown)):
            self.ultimo_uso = time.monotonic()
        await super().on_event(event)

    def revisar_inactividad(self):
        if not self.ocupado and time.monotonic() - self.ultimo_uso > INACTIVIDAD:
            self.exit(message=f'La app se cerró tras {INACTIVIDAD // 60} minutos sin uso.')

    # ------------------------------------------------------------ pintar
    def pintar(self):
        activas = [p for p in self.lista if p['estado'] == 'activo']
        remotas = [p for p in activas if p['ip_vpn'] != '-']
        self.query_one('#resumen', Static).update(
            f'[b]{len(activas)}[/] usuarios activos · [b]{len(remotas)}[/] con acceso remoto')
        lineas = []
        if self.cambios:
            lineas.append(('aviso', f'[b]Cambios en archivos importantes[/] ({len(self.cambios)}): {escape("; ".join(self.cambios))}'))
        for c in self.claves_vencen:
            cuando = f'venció hace {-c["dias"]} días' if c['dias'] < 0 else f'vence en {c["dias"]} días'
            lineas.append(('peligro' if c['dias'] < 0 else 'aviso', f'[b]Clave de {escape(c["usuario"])}[/] ({c["tipo"]}): {cuando}'))
        lineas += self.avisos_certificado()
        cuenta = self.instalacion.get('cuenta_inicial')
        if cuenta:
            lineas.append(('aviso', f'[b]Cuenta de instalación «{escape(cuenta)}»[/]: sigue entrando por SSH y por el panel web. '
                           'Compruebe que su cuenta de administrador entra y ciérrela.'))
        self.query_one('#i-cuenta').display = bool(cuenta)
        nb = len(self.bloqueos.get('ips', [])) + len(self.bloqueos.get('cuentas', []))
        if nb:
            lineas.append(('aviso', f'[b]Bloqueos activos[/] ({nb}): direcciones o cuentas bloqueadas por intentos fallidos (Servidor > Bloqueos)'))
        if self.red.get('pending'):
            lineas.append(('peligro', '[b]Red del servidor[/]: cambio sin confirmar, se deshace solo (Servidor > Red del servidor)'))
        caja = self.query_one('#pendientes')
        caja.remove_children()
        caja.mount(*[Static(t, classes=f'aviso {n}') for n, t in lineas] or [Static('Nada pendiente.', classes='aviso bien')])
        self.pintar_tabla()
        self.pintar_areas()
        self.pintar_vigilancia()
        self.pintar_servidor()
        self.tonos()
        if self.usuario in {x['usuario'] for x in self.lista}:  # un usuario recién eliminado ya no tiene ficha que repintar
            self.run_worker(self.pintar_ficha())

    def tonos(self):
        """Colorea el resumen de cada ajuste del Servidor según lo que dice (solo aspecto)."""
        for w in self.query('.col-valor'):
            t = str(w.render()).lower()
            w.set_class(any(x in t for x in ('vencer', 'vencido', 'abierta', 'sin confirmar')), 'aviso-v')
            w.set_class(t.startswith('activo'), 'bien-v')

    def avisos_certificado(self):
        c = self.certificado
        if not c:
            return []
        out = []
        if c['certificado'] != 'vigente':
            dias = int(c['dias_restantes'])
            out.append(('peligro' if dias < 0 else 'aviso', '[b]Certificado de la VPN[/]: ' + (f'venció hace {-dias} días' if dias < 0 else f'vence en {dias} días')
                        + ' (Servidor > Certificado de la VPN)'))
        if 'anterior_huella' in c:
            out.append(('aviso', '[b]Certificado de la VPN[/]: cambio hecho sin cerrar (Servidor > Certificado de la VPN)'))
        return out

    def pintar_tabla(self):
        t = self.query_one('#tabla-personas', DataTable)
        buscar = self.query_one('#filtro', Input).value.strip().lower()
        pos = t.cursor_row
        t.clear()
        for p in self.lista:
            if buscar in f'{p["usuario"]} {p["rol"]}'.lower():
                t.add_row(p['usuario'], p['rol'], Text('Sí', style='bold #7fbf7f') if p['ip_vpn'] != '-' else Text('No', style='dim'),
                          Text('Activa', style='#7fbf7f') if p['estado'] == 'activo' else Text('Sin acceso', style='bold #e06c6c'),
                          p['clave_vence'], key=p['usuario'])
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def pintar_areas(self):
        t = self.query_one('#tabla-areas', DataTable)
        pos = t.cursor_row
        t.clear()
        for nombre, a in sorted(self.areas.items()):
            t.add_row(nombre, str(len(a['miembros'])), Text('Sí', style='bold #7fbf7f') if a['direccion_lee'] else Text('No', style='dim'), key=nombre)
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def pintar_vigilancia(self):
        self.query_one('#i-cambios').display = bool(self.cambios)
        self.query_one('#cambios', Static).update(
            f'[b]Hay {len(self.cambios)} aviso(s) sobre archivos importantes[/]\n' + escape('\n'.join(self.cambios)) +
            '\n\n¿Reconoce estos cambios?' if self.cambios else 'Sin cambios desde la última revisión.')
        self.boton('revisar').display = bool(self.cambios)
        self.query_one('#p-cambios').display = self.pestana == 'cambios'
        self.query_one('#p-accesos').display = self.pestana == 'accesos'
        for b in self.query('#pestanas Button'):
            b.set_class(b.name == f'pestana-{self.pestana}', 'activa')
        t = self.query_one('#tabla-eventos', DataTable)
        t.clear()
        for e in reversed(getattr(self, 'eventos', [])):
            dia, _, resto = e['ts'].partition('T')
            t.add_row(dia, resto[:5], ORIGEN.get(e['src'], e['src']), e['user'], e['ip'],
                      ('Entró' if e['ok'] else 'Rechazado') + (' *' if e.get('off') else ''))

    def pintar_servidor(self):
        i, c = self.internet, self.accesos
        activo = i.get('acceso_internet') == 'si'
        resumen = (f'Activo: {i.get("direccion")}' if activo else 'Apagado') if i else '-'
        correo = c.get('correo', {})
        self.query_one('#r-internet', Static).update(resumen)
        self.query_one('#r-correo', Static).update(
            ('Activo' if correo.get('enabled') else 'Apagado') if correo else '-')
        a = c.get('acceso', {})
        self.query_one('#r-horario', Static).update(f'{a.get("start")} a {a.get("end")}' if a else '-')
        self.query_one('#internet', Static).update(
            f'Estado: [b]{"encendido" if activo else "apagado"}[/]\n' +
            (f'Dirección: {escape(i.get("direccion", ""))}\nActualización del DNS: {i.get("actualizador")}\n'
             f'Puerto de la VPN desde internet: {i.get("puerto_1194_desde_internet")}\n' if activo else '') +
            f'Los perfiles apuntan a: {escape(i.get("perfiles_apuntan_a", "-"))}')
        self.query_one('#int-apagado').display = not activo
        self.query_one('#int-activo').display = activo
        self.query_one('#correo', Static).update(
            f'Estado: [b]{"encendido" if correo.get("enabled") else "apagado"}[/]\n'
            f'Servicio: {correo.get("preset")} ({correo.get("host") or "predeterminado"}:{correo.get("port")})\n'
            f'Cuenta que envía: {escape(correo.get("user") or "-")}\n'
            f'Reciben los avisos: {escape(", ".join(correo.get("recipients", [])) or "nadie todavía")}\n'
            f'Contraseña guardada: {"sí" if c.get("clave_correo_guardada") else "no"}' if correo else '-')
        self.query_one('#horario', Static).update(
            f'Días: {", ".join(DIAS.get(x, x) for x in a.get("workdays", []))}\nDe {a.get("start")} a {a.get("end")}\n'
            f'Revisión de accesos cada {a.get("interval_minutes")} minutos' if a else '-')
        self.pintar_certificado()
        self.pintar_red()
        self.pintar_plazos()
        self.pintar_aide()
        self.pintar_restaurar()
        self.pintar_bloqueos()
        self.pintar_instalacion()
        t = self.query_one('#tabla-feriados', DataTable)
        t.clear()
        for dia, nombre in self.feriados.items():
            t.add_row(dia, nombre, key=dia)

    def pintar_aide(self):
        a = self.aide
        if not a:
            self.query_one('#r-aide', Static).update('-')
            return self.query_one('#aide', Static).update('-')
        activos = [g for g in a['grupos'] if g['activo']]
        self.query_one('#r-aide', Static).update(f'{len(activos)} de {len(a["grupos"])} grupos')
        base = a['base']
        self.query_one('#aide', Static).update(
            (f'Foto guardada el {base["creada"][:16].replace("T", " ")} por {escape(base["por"])}' if base else 'Todavía no hay foto guardada') +
            f'\nComparación diaria desde las {a["revision_diaria"]["hora"]} (hasta {a["revision_diaria"]["retraso_max_min"]} min después)\n'
            f'La comparación aparece en los avisos de Inicio: {"sí" if a["comparar_en_check"] else "no"}\n'
            f'Rutas excluidas: {len(a["excluidos"])}')
        t = self.query_one('#tabla-grupos', DataTable)
        pos = t.cursor_row
        t.clear()
        for g in a['grupos']:
            t.add_row('Sí' if g['activo'] else 'No', g['titulo'], str(len(g['rutas'])), key=g['nombre'])
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def grupo_elegido(self):
        t = self.query_one('#tabla-grupos', DataTable)
        if not t.row_count:
            self.notify('No hay grupos.', severity='warning')
            return None
        nombre = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
        return next(g for g in self.aide['grupos'] if g['nombre'] == nombre)

    def pintar_bloqueos(self):
        b = self.bloqueos
        filas = [(f'ip|{x["ip"]}', 'Dirección IP', x['ip'], f'Bloqueada por intentos fallidos en {JAULAS.get(x["jaula"], x["jaula"])} (dura 1 hora)')
                 for x in b.get('ips', [])]
        filas += [(f'cuenta|{x["cuenta"]}', 'Cuenta de administración', x['cuenta'], f'Bloqueada por claves erróneas; se libera sola en {x["minutos"]} min')
                  for x in b.get('cuentas', [])]
        self.query_one('#r-bloqueos', Static).update(f'{len(filas)} activo(s)' if filas else 'Ninguno')
        self.query_one('#bloqueos', Static).update('' if filas else 'No hay direcciones ni cuentas bloqueadas.')
        t = self.query_one('#tabla-bloqueos', DataTable)
        pos = t.cursor_row
        t.clear()
        for clave, que, quien, detalle in filas:
            t.add_row(que, escape(quien), detalle, key=clave)
        t.display = bool(filas)
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def pintar_restaurar(self):
        r = self.restaurar
        if not r:
            self.query_one('#r-restaurar', Static).update('-')
            return self.query_one('#restaurar', Static).update('-')
        n = len(r['puntos'])
        self.query_one('#r-restaurar', Static).update(f'{n} punto(s)' if n else 'Ninguno todavía')
        libre = f'{r["libre_bytes"] // 2**20} MiB libres' if r.get('libre_bytes') is not None else ''
        self.query_one('#restaurar', Static).update(
            f'Se guardan en {escape(r["carpeta"])} ({"disco de datos" if r["disco_de_datos"] else "mismo disco del sistema"}); {libre}. '
            f'Ocupan {r.get("total_bytes", 0) // 1024} KiB en total. Se conservan los {r["conservar"]} más nuevos: al pasar de ese número se borra el más antiguo (queda en el historial).'
            + ('' if r['disco_de_datos'] else '\nAviso: están en el mismo disco del sistema; si ese disco falla, también se pierden. '
               'Con un disco aparte en /srv/samba se guardan allí.'))
        t = self.query_one('#tabla-puntos', DataTable)
        pos = t.cursor_row
        t.clear()
        for x in r['puntos']:
            t.add_row(x['fecha'][:16], 'Antes de restaurar' if x['tipo'] == 'previo' else 'Manual', str(x['archivos']), f'{max(1, x["bytes"] // 1024)} KiB', x['usuario'],
                      escape(x['nota']), key=x['id'])
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def punto_elegido(self):
        t = self.query_one('#tabla-puntos', DataTable)
        if not t.row_count:
            self.notify('No hay puntos de restauración.', severity='warning')
            return None
        pid = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
        return next(x for x in self.restaurar['puntos'] if x['id'] == pid)

    def pintar_instalacion(self):
        i = self.instalacion
        if not i:
            self.query_one('#r-instalacion', Static).update('-')
            return
        etapas, cuenta = i['etapas'], i['cuenta_inicial']
        pendientes = [e for e in etapas if e['estado'] != 'hecha']
        self.query_one('#r-instalacion', Static).update(
            'Cuenta de instalación abierta' if cuenta else f'{len(pendientes)} etapa(s) por hacer' if pendientes else 'Completa')
        t = self.query_one('#tabla-etapas', DataTable)
        t.clear()
        for e in etapas:
            t.add_row(e['numero'], e['descripcion'], e['estado'], key=e['numero'])
        self.query_one('#cuenta-inicial', Static).update(
            f'[b]Cuenta de instalación «{escape(cuenta)}»: abierta.[/] Es la cuenta con la que se instaló el servidor y todavía entra por SSH y por el panel web. '
            'Mientras siga abierta, el servidor no está terminado: quien conozca su contraseña puede entrar a distancia. '
            'Ciérrela cuando haya comprobado que su cuenta de administrador (adm-…) entra. Seguirá sirviendo en la consola del servidor, para emergencias. '
            'Si falla el cierre, la configuración anterior se restaura sola; la guía de instalación explica qué hacer.'
            if cuenta else 'La cuenta de instalación está cerrada: solo entran las cuentas de administración.')
        self.query_one('#inst-cuenta').display = bool(cuenta)

    def pintar_plazos(self):
        c, k = self.plazos.get('claves', {}), self.plazos.get('cert', {})
        self.query_one('#r-plazos', Static).update(f'Claves {c["max_days"]} días' if c else '-')
        self.query_one('#plazos', Static).update(
            f'Las claves duran {c["max_days"]} días y se avisa {c["warn_days"]} días antes.\n'
            f'El certificado de la VPN se avisa {k["warn_days"]} días antes de vencer; el próximo que se cree dura {k["validity_days"]} días.' if c else '-')

    def pintar_red(self):
        r = self.red
        pendiente = r.get('pending', '')
        self.query_one('#r-red', Static).update(('Cambio sin confirmar' if pendiente else r.get('address', '-')) if r else '-')
        self.query_one('#red', Static).update(
            f'Dirección: {escape(r.get("address", "-"))}\nRouter: {escape(r.get("gateway", "-"))}\n'
            f'DNS: {escape(r.get("dns", "-").replace(",", ", "))}\n'
            f'PC de administración: {escape(r.get("admin_pc") or "ninguno")}\n' +
            (f'\n[b]Cambio sin confirmar[/] ({escape(pendiente)}): si no se confirma pronto, vuelve la red anterior.' if pendiente else '')
            if r else '-')
        self.query_one('#red-normal').display = not pendiente
        self.query_one('#red-pendiente').display = bool(pendiente)
        self.query_one('#red-ayuda', Static).update(
            'Abra la app desde una conexión NUEVA a la dirección nueva y confirme aquí. Si no puede entrar, espere: la red anterior vuelve sola.'
            if pendiente else '')

    def pintar_certificado(self):
        c = self.certificado
        self.query_one('#r-certificado', Static).update(
            {'vigente': 'Vigente', 'por_vencer': 'Por vencer', 'vencido': 'Vencido'}[c['certificado']] if c else '-')
        if not c:
            return self.query_one('#cert', Static).update('-')
        sig = c['siguiente']
        ant = 'anterior_huella' in c
        estado = {'vigente': 'vigente', 'por_vencer': '[b]por vencer[/]', 'vencido': '[b]vencido[/]'}[c['certificado']]
        txt = f'Estado: {estado}\nVence: {c["vence"]} (en {c["dias_restantes"]} días)\nHuella: {c["huella"][:23]}...\n'
        if sig != 'no':
            txt += (f'\n[b]Certificado nuevo {"listo para cambiar" if sig == "listo" else "preparado"}[/]: vence {c["siguiente_vence"]}\n'
                    f'Perfiles entregados: {c["entregados"]}\n' + (f'Faltan: {escape(", ".join(c["pendientes"]))}\n' if c['pendientes'] else ''))
        if ant:
            txt += f'\n[b]Cambio hecho el {c["anterior_cambiado"]}[/], todavía sin cerrar: se puede deshacer.\n'
        self.query_one('#cert', Static).update(txt)
        self.query_one('#cert-nada').display = sig == 'no' and not ant
        self.query_one('#cert-siguiente').display = sig != 'no'
        self.query_one('#cert-anterior').display = ant
        self.boton('cert-entregado').display = bool(c['pendientes'])
        self.query_one('#cert-ayuda', Static).update(
            'Entregue el perfil nuevo a cada usuario (Usuarios > Nuevo QR o clave) y márquelo aquí.' if sig == 'preparado' else
            'Cuando todo funcione, «Cerrar el cambio» quita la huella vieja y ya no se podrá deshacer.' if ant else '')

    def area_elegida(self):
        t = self.query_one('#tabla-areas', DataTable)
        if not t.row_count:
            self.notify('No hay áreas todavía.', severity='warning')
            return None
        return t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value

    async def pintar_ficha(self):
        p = await self.pedir(d.persona, self.usuario)
        if p is None:       # la persona ya no existe: se vuelve a leer la lista para que no siga apareciendo
            self.action_ir('personas')
            return await self.refrescar()
        self.persona_actual = p
        self.query_one('#ficha-nombre', Static).update(f'{escape(p.get("name", ""))} ({escape(self.usuario)})')
        self.query_one('#ficha-datos', Static).update(
            f'Área: {escape(p["role"])}\nCorreo: {escape(p.get("email", "-"))}\n'
            f'Situación: {"activa" if p["status"] == "active" else "sin acceso"}')
        activa = p['status'] == 'active'
        remoto = p.get('vpn') == 'yes'
        fijo = p['role'] in FIJOS
        self.query_one('#f-remoto').display = activa
        self.query_one('#f-carpetas').display = activa
        self.query_one('#f-cuenta').display = activa
        self.query_one('#f-delicado').display = activa
        self.query_one('#f-apagada').display = not activa
        admin = p.get('admin', 'no')
        self.query_one('#f-admin').display = activa and remoto and p['role'] == ROL_ADMIN
        self.query_one('#est-admin', Static).update(
            '[b]Cuenta de administración[/]: ' + (f'{escape(admin)} (la clave vence el {escape(p.get("admin_password_expires", "-"))})' if admin != 'no' else 'no tiene'))
        self.query_one('#admin-si').display = admin != 'no'
        self.query_one('#admin-no').display = admin == 'no'
        self.boton('cambiar-area').display = len(self.roles) > 1
        self.query_one('#est-remoto', Static).update(
            ('[b #7fbf7f]Activo[/] · desde ' + p['ip'] if remoto else '[dim]Sin acceso remoto[/]') + (' (siempre, por su área)' if fijo else ''))
        self.query_one('#remoto-si').display = remoto
        self.query_one('#remoto-no').display = activa and not remoto
        self.boton('remoto-quitar').display = not fijo

    def boton(self, nombre):
        return next(b for b in self.query('Button') if b.name == nombre)

    # ------------------------------------------------------------ navegación
    def action_ir(self, vista):
        self.query_one(ContentSwitcher).current = vista
        for b in self.query('#nav Button'):
            b.set_class(b.name == f'ir-{VISTAS[vista]}', 'activa')
        self.call_after_refresh(self.enfocar_pagina, vista)
        self.barra()
        self.refresh_bindings()

    def check_action(self, accion, parametros):
        """El pie solo muestra las teclas que valen en la pantalla actual."""
        vista = self.query_one(ContentSwitcher).current
        if accion in ('buscar', 'nueva'):
            return vista == 'personas'
        if accion == 'atras':
            return vista == 'ficha'
        return True

    def enfocar_pagina(self, vista):
        """El foco pasa al primer botón o tabla de la página (no a una pestaña de arriba, que quedaría dorada aunque otra esté activa).
        Los campos de texto se saltan: capturarían las teclas 1-5, n y q."""
        pagina = self.query_one(f'#{vista}')
        for w in self.screen.focus_chain:
            if pagina in w.ancestors and not isinstance(w, Input):
                return w.focus()
        self.set_focus(None)

    def action_atras(self):
        if self.query_one(ContentSwitcher).current == 'ficha':
            self.action_ir('personas')

    def action_ayuda(self):
        self.run_worker(self.mostrar_ayuda())

    async def mostrar_ayuda(self):
        await self.push_screen_wait(Texto('Ayuda', AYUDA))

    def action_buscar(self):
        self.action_ir('personas')
        self.query_one('#filtro', Input).focus()

    def on_input_changed(self, e):
        if e.input.id == 'filtro':
            self.pintar_tabla()

    def on_data_table_row_selected(self, e):
        if e.data_table.id != 'tabla-personas':     # las otras tablas se eligen con el cursor y los botones
            return
        self.usuario = e.row_key.value
        self.action_ir('ficha')
        self.run_worker(self.pintar_ficha())

    def on_button_pressed(self, e):
        n = e.button.name or ''
        if n.startswith('ir-'):
            self.action_ir(n[3:])
        else:
            self.run_worker(self.hacer(n))

    # ------------------------------------------------------------ acciones
    async def hacer(self, accion):
        u = self.usuario
        p = getattr(self, 'persona_actual', {})
        quien = f'{p.get("name", u)} ({u})'
        if accion == 'nueva':
            return await self.alta()
        if accion.startswith(('pestana-', 'informe-')) or accion in ('revisar', 'comparar', 'que-es'):
            return await self.vigilancia(accion)
        if accion.startswith(('internet-', 'correo', 'feriado-', 'cert-', 'red-', 'plazos-', 'aide-', 'restaurar-', 'instalacion-', 'bloqueos-')) or accion == 'horario':
            return await self.servidor(accion)
        if accion in ('clave-vpn', 'clave-samba', 'otp'):
            orden, texto = {'clave-vpn': ('passwd', 'Se crea una clave VPN nueva. La anterior deja de servir.'),
                            'clave-samba': ('smb-passwd', 'Se crea una clave nueva para las carpetas. La anterior deja de servir.'),
                            'otp': ('otp-reset', 'Se crea un código QR nuevo. El del teléfono actual deja de servir.')}[accion]
            if await self.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await self.cambiar(u, orden, u)
        elif accion == 'perfil':
            # no cambia llaves ni claves: vuelve a armar el mismo perfil y lo ofrece para copiar
            await self.cambiar(u, 'profile', u, quien=quien)
        elif accion == 'area-nueva':
            await self.area_formulario()
        elif accion == 'area-cambiar':
            area = self.area_elegida()
            if area:
                await self.area_formulario(area)
        elif accion == 'area-eliminar':
            area = self.area_elegida()
            if area:
                await self.cambiar_area(f'Eliminar el área {area}', f'Área: {area}\nLos usuarios del área deben pasar antes a otra.',
                                        'area-del', area, escribir=area, aceptar='Eliminar el área')
        elif accion == 'carpetas-sync':
            await self.cambiar_area('Reponer carpetas', 'Deja las carpetas compartidas como dice la configuración de áreas.', 'shares-sync')
        elif accion == 'editar':
            v = await self.push_screen_wait(Formulario(f'Editar a {quien}', [
                Campo('nombre', 'Nombre completo', p.get('name', '')), Campo('correo', 'Correo', p.get('email', ''))],
                validar=lambda v: None if v['nombre'] and CORREO.fullmatch(v['correo']) else 'Falta el nombre o el correo no es válido.'))
            if v:
                await self.cambiar(u, 'edit', u, stdin=f'{v["nombre"]}\n{v["correo"]}\n')
        elif accion == 'cambiar-area':
            nuevo = await self.push_screen_wait(Elegir(f'Nueva área de {quien}', [(r, r) for r in self.roles if r != p.get('role')],
                                                      'Cambia las carpetas a las que tiene acceso.'))
            if nuevo and await self.push_screen_wait(Confirmar('Confirmar', f'Pasa de {p.get("role")} a {nuevo}.', persona=quien)):
                extra = ['--vpn', 'yes'] if p.get('vpn') == 'yes' and self.roles[nuevo]['vpn'] == 'con_opcion' else []
                await self.cambiar(u, 'setrole', u, nuevo, *extra, quien=quien)
        elif accion in ('deshabilitar', 'habilitar'):
            texto = ('No podrá entrar a la VPN ni a las carpetas. Sus archivos se conservan.' if accion == 'deshabilitar'
                     else 'Vuelve a poder entrar a la VPN y a las carpetas.')
            if await self.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await self.cambiar(u, 'disable' if accion == 'deshabilitar' else 'enable', u, quien=quien)
        elif accion == 'mas':
            cual = await self.push_screen_wait(Elegir(f'Más opciones de {quien}', [
                ('rotar', 'Renovar el perfil VPN (el anterior deja de servir)'), ('eliminar', 'Eliminar al usuario')]))
            if cual == 'rotar' and await self.push_screen_wait(Confirmar('Confirmar', 'Se revoca el perfil VPN actual y se crea uno nuevo.', persona=quien)):
                await self.cambiar(u, 'key-rotate', u, quien=quien)
            elif cual == 'eliminar' and await self.push_screen_wait(Confirmar(
                    'Eliminar al usuario', 'Se borra su cuenta y su acceso. Sus archivos pasan a la carpeta de archivo.',
                    escribir=u, aceptar='Eliminar', persona=quien)):
                if await self.cambiar(u, 'del', u, quien=quien):
                    self.action_ir('personas')
        elif accion.startswith('admin-'):
            await self.administracion(accion)
        elif accion in ('remoto-dar', 'remoto-quitar'):
            dar = accion == 'remoto-dar'
            texto = ('Podrá entrar a los archivos desde fuera de la oficina. Se le entregan clave y QR.' if dar
                     else 'Dejará de poder entrar desde fuera. Sus archivos en la oficina no cambian.')
            if await self.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await self.cambiar(u, 'vpn-add' if dar else 'vpn-del', u)

    async def administracion(self, accion):
        """Cuenta de administración (adm-…) del usuario de la ficha: crear, clave nueva, eliminar."""
        u, p = self.usuario, self.persona_actual
        quien, adm = f'{p.get("name", u)} ({u})', 'adm-' + u
        if accion == 'admin-crear':
            v = await self.push_screen_wait(Formulario(
                f'Cuenta de administración de {quien}', [Campo('llave', 'Llave pública SSH (una línea, ssh-ed25519 ...)', ayuda='La genera el usuario con ssh-keygen -t ed25519; se pega la línea del archivo .pub')],
                nota=f'Se crea {adm}: sudo, entrada por SSH con esa llave y usuario del panel web. Se entrega una clave que se muestra una sola vez.',
                validar=lambda v: None if re.fullmatch(r'(ssh-ed25519|sk-ssh-ed25519@openssh\.com) \S+( .*)?', v['llave'])
                else 'Pegue la línea completa de la llave pública (empieza con ssh-ed25519).', aceptar='Crear la cuenta'))
            if not v:
                return
            # la herramienta lee la llave de un archivo: temporal privado (0600), que se borra al terminar
            with tempfile.NamedTemporaryFile('w', suffix='.pub', delete=False) as f:
                f.write(v['llave'] + '\n')
            try:
                await self.cambiar(u, 'admin-add', u, '--pubkey', f.name, quien=quien)
            finally:
                os.unlink(f.name)
        elif accion == 'admin-clave':
            if await self.push_screen_wait(Confirmar('Confirmar', f'Se crea una clave de administración nueva para {adm}. La anterior deja de servir.', persona=quien)):
                await self.cambiar(u, 'admin-passwd', u, quien=quien)
        elif accion == 'admin-eliminar':
            if await self.push_screen_wait(Confirmar(
                    'Eliminar la cuenta de administración', f'Se borran {adm}, su carpeta, su llave SSH y su usuario del panel web. La cuenta diaria de {u} no cambia.',
                    escribir=adm, aceptar='Eliminar la cuenta', persona=quien)):
                await self.cambiar(u, 'admin-del', u, quien=quien, forzar=(
                    'Última cuenta de administración', 'Si sigue, el servidor se queda sin administradores: solo servirá la consola del servidor.', adm))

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
        await self.refrescar()
        return r

    async def cerrar_cuenta_instalacion(self):
        cuenta = self.instalacion.get('cuenta_inicial')
        if not cuenta:
            return self.notify('La cuenta de instalación ya está cerrada.')
        if not await self.push_screen_wait(Confirmar(
                'Cerrar la cuenta de instalación',
                f'«{cuenta}» dejará de entrar por SSH y por el panel web. Seguirá entrando en la consola del servidor, para emergencias.\n\n'
                'Antes de seguir, compruebe en otra conexión que su cuenta de administrador (adm-…) entra al servidor y al panel web. '
                'Si algo falla al cerrar, la configuración anterior se restaura sola.',
                escribir='CERRAR', aceptar='Cerrar la cuenta')):
            return
        r = await self.aplicar('wv-install', '--cerrar-cuenta-inicial', json_=False)
        if r is not None:
            await self.push_screen_wait(Texto('Cuenta de instalación cerrada', '\n'.join(r['salida'][-4:])))

    async def restaurar_accion(self, accion):
        if accion == 'restaurar-crear':
            v = await self.push_screen_wait(Formulario('Crear un punto de restauración', [
                Campo('nota', 'Para qué es (opcional)', ayuda='Ej.: antes de cambiar la IP. Hasta 120 caracteres.')],
                validar=lambda v: None if len(v['nota']) <= 120 else 'La nota admite hasta 120 caracteres.', aceptar='Crear'))
            if v is None:
                return
            return await self.aplicar('wv-restaurar', 'crear', *(['--nota', v['nota']] if v['nota'].strip() else []), aviso='Punto creado.')
        if accion == 'restaurar-historial':
            lineas = await self.pedir(d.historial_restaurar)
            return await self.push_screen_wait(Texto('Historial de puntos de restauración', '\n'.join(lineas or []) or 'Sin registros.')) if lineas is not None else None
        x = self.punto_elegido()
        if not x:
            return
        quien = f'{x["fecha"][:16]}, {x["usuario"]}, {x["archivos"]} archivos' + (f'\n«{x["nota"]}»' if x['nota'] else '')
        if accion == 'restaurar-quitar':
            if await self.push_screen_wait(Confirmar('Quitar el punto', f'{quien}\n\nSe borra esta copia. No cambia el servidor.', aceptar='Quitar')):
                await self.aplicar('wv-restaurar', 'quitar', x['id'], aviso='Punto borrado.')
            return
        if await self.push_screen_wait(Confirmar(
                'Restaurar la configuración',
                f'{quien}\n\nSe reponen los archivos de configuración de ese momento sobre los actuales: lo que cambió después en ellos se pierde. '
                'Antes se guarda un punto nuevo para poder deshacerlo. No se tocan las personas ni sus claves.\n'
                'Si se cambia la red, hágalo desde la consola del servidor: la conexión puede cortarse.', escribir='RESTAURAR', aceptar='Restaurar')):
            r = await self.aplicar('wv-restaurar', 'restaurar', x['id'])
            if r is not None:
                await self.push_screen_wait(Texto('Configuración restaurada', '\n'.join(r['salida'])))

    async def aide_accion(self, accion):
        a = self.aide
        aviso = 'Guardado. Falta aprobar la foto nueva en Vigilancia > Revisar y aprobar.'
        if accion == 'aide-historial':
            lineas = await self.pedir(d.historial_aide)
            return await self.push_screen_wait(Texto('Quién actualizó la foto', '\n'.join(lineas or []) or 'Sin registros.')) if lineas is not None else None
        if accion == 'aide-hora':
            h = a['revision_diaria']
            v = await self.push_screen_wait(Formulario('Hora y comparación', [
                Campo('hora', 'Hora de la comparación diaria (HH:MM)', h['hora']),
                Campo('retraso', 'Minutos de margen (0 a 720)', str(h['retraso_max_min']), ayuda='El servidor elige un momento al azar dentro de ese margen.'),
                Campo('check', '¿Mostrar la comparación en los avisos de Inicio?', tipo='marca', valor=a['comparar_en_check'])],
                validar=lambda v: None if re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', v['hora']) and v['retraso'].isdigit()
                else 'La hora va como HH:MM y el margen es un número.'))
            if not v:
                return
            nuevos = [x for x, cambio in ((f'daily_time={v["hora"]}', v['hora'] != h['hora']),
                                          (f'random_delay_minutes={v["retraso"]}', v['retraso'] != str(h['retraso_max_min'])),
                                          (f'check_in_wv_check={"true" if v["check"] else "false"}', v['check'] != a['comparar_en_check'])) if cambio]
            if not nuevos:
                return self.notify('No cambió nada.')
            return await self.aplicar('wv-aide', 'set', *nuevos, '--apply', aviso='Guardado y aplicado.')
        if accion in ('aide-excl',):
            op = await self.push_screen_wait(Elegir('Rutas excluidas de la comparación', [('mas', 'Agregar una exclusión'), ('menos', 'Quitar una exclusión')],
                                                    nota='\n'.join(a['excluidos']) or 'No hay exclusiones.'))
            if op == 'mas':
                v = await self.push_screen_wait(Formulario('Agregar exclusión', [Campo('ruta', 'Ruta que no se compara', ayuda='Empieza con /')],
                                                           validar=lambda v: None if v['ruta'].startswith('/') else 'La ruta empieza con /.'))
                if v:
                    await self.aplicar('wv-aide', 'exclude', 'add', v['ruta'], '--apply', aviso=aviso)
            elif op == 'menos':
                if not a['excluidos']:
                    return self.notify('No hay exclusiones.', severity='warning')
                ruta = await self.push_screen_wait(Elegir('¿Qué exclusión se quita?', [(x, x) for x in a['excluidos']]))
                if ruta and await self.push_screen_wait(Confirmar('Quitar exclusión', f'{ruta} volverá a compararse.', aceptar='Quitar')):
                    await self.aplicar('wv-aide', 'exclude', 'del', ruta, '--apply', aviso=aviso)
            return
        g = self.grupo_elegido()
        if not g:
            return
        if accion == 'aide-rutas':
            await self.push_screen_wait(Texto(g['titulo'], '\n'.join(g['rutas']) + ('' if g['activo'] else '\n\n(grupo apagado: no se compara)')))
        elif accion == 'aide-grupo':
            nuevo = 'off' if g['activo'] else 'on'
            if await self.push_screen_wait(Confirmar(
                    ('Dejar de vigilar' if nuevo == 'off' else 'Vigilar') + f': {g["titulo"]}',
                    ('Los cambios en estos archivos ya no se avisarán.' if nuevo == 'off' else 'Estos archivos entran en la comparación diaria.')
                    + '\nDespués hay que aprobar la foto nueva en Vigilancia.', aceptar='Sí')):
                await self.aplicar('wv-aide', 'group', g['nombre'], nuevo, '--apply', aviso=aviso)
        elif accion == 'aide-ruta-mas':
            v = await self.push_screen_wait(Formulario(f'Agregar ruta a {g["titulo"]}', [Campo('ruta', 'Ruta a vigilar', ayuda='Empieza con /. Una carpeta incluye lo que hay dentro.')],
                                                       validar=lambda v: None if v['ruta'].startswith('/') else 'La ruta empieza con /.'))
            if v:
                await self.aplicar('wv-aide', 'path', 'add', g['nombre'], v['ruta'], '--apply', aviso=aviso)
        elif accion == 'aide-ruta-menos':
            ruta = await self.push_screen_wait(Elegir(f'¿Qué ruta se quita de {g["titulo"]}?', [(x, x) for x in g['rutas']]))
            if ruta and await self.push_screen_wait(Confirmar('Quitar ruta', f'{ruta} dejará de vigilarse.', aceptar='Quitar')):
                await self.aplicar('wv-aide', 'path', 'del', g['nombre'], ruta, '--apply', aviso=aviso)

    async def plazos_cambiar(self):
        c, k = self.plazos['claves'], self.plazos['cert']
        campos = [('claves.max_days', 'Días que dura una clave', c['max_days']), ('claves.warn_days', 'Días de aviso antes de que venza una clave', c['warn_days']),
                  ('cert.warn_days', 'Días de aviso antes de que venza el certificado', k['warn_days']),
                  ('cert.validity_days', 'Días que durará el próximo certificado', k['validity_days'])]
        v = await self.push_screen_wait(Formulario('Plazos de vencimiento', [Campo(n.replace('.', '_'), t, str(x)) for n, t, x in campos],
                                                   nota='Solo números. La herramienta revisa los límites y explica si alguno no vale.',
                                                   validar=lambda v: None if all(x.isdigit() for x in v.values()) else 'Escriba solo números de días.'))
        if v:  # solo lo que cambió, en una llamada: la herramienta valida el conjunto y guarda todo o nada
            nuevos = [f'{n}={v[n.replace(".", "_")]}' for n, _, x in campos if v[n.replace('.', '_')] != str(x)]
            if not nuevos:
                return self.notify('No cambió ningún plazo.')
            r = await self.cambiar('', 'plazos', *nuevos)
            if r:
                self.notify('Plazos guardados.')

    async def red_accion(self, accion):
        r = self.red
        if accion == 'red-confirmar':
            if await self.push_screen_wait(Confirmar(
                    'Confirmar el cambio de red', 'Solo vale si esta conexión es NUEVA y llegó a la dirección nueva. Al confirmar, el cambio '
                    'queda definitivo y ya no se deshace.', aceptar='Confirmar')):
                salida = await self.aplicar('wv-setip', '--confirmar', json_=False)
                if salida:
                    await self.push_screen_wait(Texto('Cambio confirmado', '\n'.join(salida['salida'])))
            return
        v = await self.push_screen_wait(Formulario('Red del servidor', [
            Campo('direccion', 'Dirección con máscara', r.get('address', ''), ayuda='Por ejemplo 192.168.1.15/24'),
            Campo('router', 'Router (puerta de enlace)', r.get('gateway', '')),
            Campo('dns', 'DNS', r.get('dns', ''), ayuda='Varios separados por coma. Vacío = dejar el actual.'),
            Campo('pc', 'PC de administración (opcional)', r.get('admin_pc', ''), ayuda='Su IP no se bloquea nunca. Vacío = ninguna.')],
            validar=lambda v: None if '/' in v['direccion'] and v['router'] else 'Escriba dirección con máscara (…/24) y router.',
            aceptar='Revisar'))
        if not v:
            return
        datos = (v['direccion'], v['router'], v['dns'].replace(' ', '') or '-', v['pc'] or '-')
        lineas = await self.pedir(d.comprobar_red, *datos, cambio=True)  # la herramienta rechaza lo peligroso sin cambiar nada
        if lineas is None:
            return
        if await self.push_screen_wait(Confirmar(
                'Cambiar la red del servidor', '\n'.join(lineas) + f'\n\nLa conexión actual puede cortarse. Tendrá {PLAZO_RED} minutos para entrar '
                'de nuevo por la dirección nueva y confirmar; si no, vuelve la red anterior.', escribir='CAMBIAR RED', aceptar='Aplicar')):
            salida = await self.aplicar('wv-setip', '--aplicar', *datos, json_=False)
            if salida:
                await self.push_screen_wait(Texto('Cambio programado', '\n'.join(salida['salida'])))

    async def certificado_accion(self, accion):
        c = self.certificado
        if accion == 'cert-preparar':
            if await self.push_screen_wait(Confirmar(
                    'Preparar el certificado nuevo', 'Se crea un certificado nuevo y se regeneran los perfiles de todos los usuarios para que '
                    'confíen en el actual y en el nuevo. El servidor sigue usando el actual: nadie se corta.', aceptar='Preparar')):
                await self.cert_hacer('preparar', titulo='Certificado nuevo preparado')
        elif accion == 'cert-entregado':
            cual = await self.push_screen_wait(Elegir('¿A quién ya se le entregó el perfil nuevo?',
                                                      [('*', 'A todas las que faltan')] + [(u, u) for u in c['pendientes']]))
            if cual:
                await self.cert_hacer('entregado', *(c['pendientes'] if cual == '*' else [cual]))
        elif accion == 'cert-cambiar':
            if await self.push_screen_wait(Confirmar(
                    'Cambiar el certificado del servidor', 'El servidor pasa a usar el certificado nuevo y OpenVPN se reinicia: las sesiones '
                    'VPN se cortan unos segundos. El anterior queda de respaldo hasta cerrar el cambio.', escribir='CAMBIAR', aceptar='Cambiar')):
                await self.cert_hacer('cambiar', titulo='Certificado cambiado', forzar=(
                    'Faltan perfiles por entregar', 'Esos usuarios perderán la VPN hasta recibir el perfil nuevo.', 'CAMBIAR'))
        elif accion == 'cert-descartar':
            if await self.push_screen_wait(Confirmar(
                    'Descartar el certificado nuevo', 'Los perfiles ya entregados siguen funcionando; se regeneran con una sola huella.',
                    aceptar='Descartar')):
                await self.cert_hacer('descartar')
        elif accion == 'cert-deshacer':
            if await self.push_screen_wait(Confirmar(
                    'Deshacer el cambio', 'Se vuelve al certificado anterior y OpenVPN se reinicia (el nuevo se descarta).',
                    escribir='DESHACER', aceptar='Deshacer')):
                await self.cert_hacer('deshacer')
        elif accion == 'cert-cerrar':
            if await self.push_screen_wait(Confirmar(
                    'Cerrar el cambio', 'Se quita la huella vieja de los perfiles y se borra la copia anterior: ya no se podrá deshacer.',
                    aceptar='Cerrar')):
                await self.cert_hacer('cerrar')

    async def cert_hacer(self, orden, *nombres, titulo='', forzar=None):
        r = await self.cambiar('', 'cert', orden, *nombres, forzar=forzar)
        if r and titulo:
            await self.push_screen_wait(Texto(titulo, '\n'.join(r['salida'])))

    async def cambiar_area(self, titulo, texto, *args, escribir=None, aceptar='Sí, aplicar'):
        """Orden de áreas: primero `--plan` (qué cambiaría), luego una sola ventana con la vista previa y la confirmación."""
        lineas = await self.pedir(d.plan, *args)
        if lineas is None:
            return None
        if not await self.push_screen_wait(Confirmar(titulo, texto + '\n\n' + '\n'.join(lineas), escribir=escribir, aceptar=aceptar)):
            return None
        r = await self.pedir(d.cambiar, *args, cambio=True)
        if r is not None:
            await self.refrescar()
        return r

    async def entregar(self, usuario, secretos):
        """Claves y QR dentro de la app, una sola vez. Sin secretos no hay nada que mostrar."""
        if not secretos:
            return self.notify('Listo.')
        lineas = [f'{ETIQUETAS[k]}: {v}' for k, v in secretos.items() if k in ETIQUETAS]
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

    async def aplicar(self, herramienta, *args, stdin='', json_=True, aviso=''):
        """Un cambio de otra herramienta (aide, access, internet): ejecutar, avisar y volver a leer."""
        r = await self.pedir(d.cambiar, *args, stdin=stdin, herramienta=herramienta, json_=json_, cambio=True)
        if r is not None:
            if aviso:
                self.notify(aviso)
            await self.refrescar()
        return r

    # ------------------------------------------------------------ vigilancia
    async def vigilancia(self, accion):
        if accion.startswith('pestana-'):
            self.pestana = accion[8:]
            return self.pintar_vigilancia()
        if accion.startswith('informe-'):
            if accion == 'informe-persona':
                v = await self.push_screen_wait(Formulario('Accesos de un usuario', [Campo('usuario', 'Usuario')],
                                                           validar=lambda v: None if v['usuario'] else 'Escriba el usuario.', aceptar='Ver'))
                if not v:
                    return
                self.informe = (30, v['usuario'], False)
            else:
                self.informe = {'informe-1': (1, '', False), 'informe-7': (7, '', False), 'informe-30': (30, '', False),
                                'informe-fuera': (30, '', True)}[accion]
            self.eventos = await self.pedir(d.informe_accesos, *self.informe) or []
            return self.pintar_vigilancia()
        if accion == 'que-es':
            return await self.push_screen_wait(Texto('¿Qué es esto?', QUE_ES))
        if accion == 'comparar':
            r = await self.pedir(d.comparar)
            if r:
                await self.push_screen_wait(Texto('Comparación con la foto guardada', '\n'.join(r['salida'])))
                await self.refrescar()      # Inicio y esta pestaña muestran lo que acaba de encontrar la comparación
            return
        # revisar: compara y prepara la base nueva; aprobar es una sola ventana con lo que cambió y la confirmación
        r = await self.pedir(d.cambiar, 'review', herramienta='wv-aide', cambio=True)
        if r is None:
            return
        if not r['datos'].get('hay_cambios'):
            self.notify('No hay cambios que aprobar.')
            return await self.refrescar()
        if await self.push_screen_wait(Confirmar('¿Reconoce estos cambios?', '\n'.join(r['salida'][:40]), aceptar='Sí, aprobarlos')):
            await self.aplicar('wv-aide', 'accept', aviso='Cambios aprobados: la foto se renovó.')

    # ------------------------------------------------------------ servidor
    async def servidor(self, accion):
        if accion == 'internet-activar':
            v = await self.push_screen_wait(Formulario('Acceso desde internet', [
                Campo('direccion', 'Dirección (dominio o IP pública fija)', self.internet.get('direccion', '')),
                Campo('url', 'URL de actualización (solo con dominio; opcional)', ayuda='Se guarda como clave: no se muestra después.', tipo='secreto')],
                aceptar='Continuar', validar=lambda v: None if v['direccion'] else 'Falta la dirección.'))
            if v and await self.push_screen_wait(Confirmar(
                    'Activar el acceso desde internet', f'Dirección: {v["direccion"]}\nLa VPN aceptará conexiones desde internet (puerto UDP 1194). '
                    'SSH, el panel web y las carpetas siguen cerrados.')):
                await self.aplicar('wv-internet', 'activar', v['direccion'], *(['-'] if v['url'] else []),
                                   stdin=v['url'] + '\n' if v['url'] else '', json_=False, aviso='Acceso desde internet activado.')
        elif accion == 'internet-apagar':
            if await self.push_screen_wait(Confirmar('Apagar el acceso desde internet', 'La VPN volverá a aceptar solo la red de la oficina. '
                                                     'Quienes trabajan desde fuera dejarán de poder entrar.', aceptar='Apagar')):
                await self.aplicar('wv-internet', 'desactivar', json_=False, aviso='Acceso desde internet apagado.')
        elif accion == 'internet-actualizar':
            await self.aplicar('wv-internet', 'actualizar', json_=False, aviso='Aviso de IP enviado al DNS.')
        elif accion == 'correo':
            c = self.accesos.get('correo', {})
            v = await self.push_screen_wait(Formulario('Correo de avisos', [
                Campo('enabled', '¿Enviar avisos por correo?', tipo='marca', valor=c.get('enabled', False)),
                Campo('user', 'Cuenta que envía (Gmail)', c.get('user', '')),
                Campo('recipients', 'Quién recibe los avisos', ', '.join(c.get('recipients', [])), ayuda='Varios correos separados por coma.')],
                aceptar='Guardar'))
            if v:  # una sola llamada: la herramienta valida el conjunto y guarda todo o nada
                await self.aplicar('wv-access', 'set', 'mail', f'user={v["user"]}', f'recipients={v["recipients"]}',
                                   f'enabled={"true" if v["enabled"] else "false"}', '--apply', aviso='Correo guardado.')
        elif accion == 'correo-clave':
            v = await self.push_screen_wait(Formulario('Contraseña del correo', [Campo('clave', 'Contraseña de aplicación', tipo='secreto')],
                                                       validar=lambda v: None if v['clave'] else 'Escriba la contraseña.', aceptar='Guardar'))
            if v:
                await self.aplicar('wv-access', 'set-password', stdin=v['clave'] + '\n', aviso='Contraseña guardada.')
        elif accion == 'correo-prueba':
            await self.aplicar('wv-access', 'test-mail', aviso='Correo de prueba enviado: revise la bandeja.')
        elif accion == 'horario':
            a = self.accesos.get('acceso', {})
            hora = re.compile(r'([01]\d|2[0-3]):[0-5]\d')

            def validar(v):
                if not (hora.fullmatch(v['start']) and hora.fullmatch(v['end'])):
                    return 'Las horas van como HH:MM, por ejemplo 08:00.'
                if v['start'] >= v['end']:
                    return 'La hora de inicio debe ser anterior a la de término.'
                if not all(x in DIAS for x in re.split(r'[,\s]+', v['dias']) if x) or not v['dias']:
                    return 'Días: ' + ', '.join(DIAS) + ' (separados por coma).'
            v = await self.push_screen_wait(Formulario('Horario laboral', [
                Campo('start', 'Desde', a.get('start', '')), Campo('end', 'Hasta', a.get('end', '')),
                Campo('dias', 'Días', ','.join(a.get('workdays', [])), ayuda=', '.join(DIAS))], validar=validar, aceptar='Guardar'))
            if v:
                await self.aplicar('wv-access', 'set', 'access', f'start={v["start"]}', f'end={v["end"]}', f'workdays={v["dias"]}',
                                   '--apply', aviso='Horario guardado.')
        elif accion.startswith('cert-'):
            await self.certificado_accion(accion)
        elif accion.startswith('red-'):
            await self.red_accion(accion)
        elif accion.startswith('aide-'):
            await self.aide_accion(accion)
        elif accion.startswith('restaurar-'):
            await self.restaurar_accion(accion)
        elif accion == 'bloqueos-actualizar':
            await self.refrescar()
        elif accion == 'bloqueos-desbloquear':
            t = self.query_one('#tabla-bloqueos', DataTable)
            if not t.row_count:
                return self.notify('No hay bloqueos.', severity='warning')
            tipo, _, objetivo = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value.partition('|')
            texto = ('Quien use esa dirección podrá volver a intentar entrar. Si el bloqueo era un ataque, volverá a producirse al fallar de nuevo.'
                     if tipo == 'ip' else 'La cuenta podrá entrar de inmediato con su clave actual. Si la persona la olvidó, cree una clave nueva en su ficha.')
            if await self.push_screen_wait(Confirmar('Levantar el bloqueo', f'{objetivo}\n\n{texto}', aceptar='Desbloquear')):
                await self.aplicar('wv-vpn', 'desbloquear', objetivo, aviso='Bloqueo levantado.')
        elif accion == 'plazos-cambiar':
            await self.plazos_cambiar()
        elif accion == 'instalacion-cerrar':
            await self.cerrar_cuenta_instalacion()
        elif accion == 'feriado-mas':
            v = await self.push_screen_wait(Formulario('Nuevo feriado', [Campo('dia', 'Fecha (AAAA-MM-DD)'), Campo('nombre', 'Nombre')],
                                                       validar=lambda v: None if re.fullmatch(r'\d{4}-\d\d-\d\d', v['dia']) and v['nombre']
                                                       else 'Escriba la fecha como AAAA-MM-DD y un nombre.', aceptar='Agregar'))
            if v:
                await self.aplicar('wv-access', 'holiday', 'add', v['dia'], v['nombre'])
        elif accion == 'feriado-menos':
            t = self.query_one('#tabla-feriados', DataTable)
            if not t.row_count:
                return self.notify('No hay feriados.', severity='warning')
            dia = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
            if await self.push_screen_wait(Confirmar('Quitar feriado', f'{dia}  {self.feriados.get(dia, "")}', aceptar='Quitar')):
                await self.aplicar('wv-access', 'holiday', 'del', dia)

    async def alta(self):
        areas = [(r, r if r in FIJOS else f'{r} (área)') for r in self.roles]
        if not areas:
            return await self.push_screen_wait(Texto('Nuevo usuario', 'No hay áreas ni roles definidos todavía.'))

        usados = set(await self.pedir(d.nombres_usados) or [])  # el servidor guarda también los eliminados: sus nombres no se reutilizan

        def validar(v):
            if not USUARIO.fullmatch(v['usuario']):
                return 'El usuario va en minúsculas y números, de 3 a 20 caracteres, y empieza con letra.'
            if v['usuario'] in usados:
                return f'«{v["usuario"]}» ya se usó (los nombres de usuarios eliminados no se reutilizan). Pruebe otro, p. ej. {v["usuario"]}2.'
            if not v['nombre']:
                return 'Falta el nombre completo.'
            if not CORREO.fullmatch(v['correo']):
                return 'El correo no es válido.'
        v = await self.push_screen_wait(Formulario('Nuevo usuario', [
            Campo('usuario', 'Usuario'), Campo('nombre', 'Nombre completo'), Campo('correo', 'Correo'),
            Campo('area', 'Área o rol', tipo='opciones', opciones=areas),
            Campo('remoto', '¿Podrá entrar desde fuera?', tipo='marca', ayuda='Solo cuenta para áreas; sistemas y dirección siempre pueden.')],
            validar=validar, aceptar='Crear'))
        if v:
            extra = ['--vpn', 'yes'] if v['remoto'] and self.roles[v['area']]['vpn'] == 'con_opcion' else []
            if await self.cambiar(v['usuario'], 'add', v['usuario'], '--role', v['area'], *extra,
                                  stdin=f'{v["nombre"]}\n{v["correo"]}\n') is None:
                return      # la herramienta lo rechazó (p. ej. nombre ya usado): no hay ficha que abrir
            self.usuario = v['usuario']
            self.action_ir('ficha')
            await self.pintar_ficha()

    async def area_formulario(self, area=None):
        """Crear (area=None) o cambiar si Dirección lee la carpeta de un área."""
        campos = [Campo('direccion', '¿Dirección puede leer esta carpeta?', tipo='marca',
                        valor=self.areas[area]['direccion_lee'] if area else False)]
        if not area:
            campos.insert(0, Campo('nombre', 'Nombre del área', ayuda='Sin espacios, en minúsculas. Será el nombre de su carpeta.'))
        v = await self.push_screen_wait(Formulario('Nueva área' if not area else f'Área {area}', campos, aceptar='Continuar',
                                                   validar=lambda v: None if area or v['nombre'] else 'Falta el nombre del área.'))
        if v:
            nombre = area or v['nombre']
            lee = 'yes' if v['direccion'] else 'no'
            await self.cambiar_area('Nueva área' if not area else f'Cambiar el área {area}', f'Área: {nombre}',
                                    'area-add' if not area else 'area-set', nombre, '--direccion-reads', lee)

    def action_nueva(self):
        self.run_worker(self.alta())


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

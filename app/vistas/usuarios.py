"""Usuarios: lista + ficha. En terminal ancha se ven a la vez (la ficha sigue al cursor); en una estrecha, Enter abre la ficha y Esc vuelve."""
import os
import re
import tempfile

from rich.markup import escape
from rich.text import Text
from textual.containers import Vertical
from textual.widgets import Collapsible, DataTable, Input, Static

import constantes as K
import datos as d
from ventanas import Campo, Confirmar, Elegir, Formulario, Texto

from .base import Maestro, bloque, fila, volver


class Usuarios(Maestro):
    ACCIONES = ('nueva', 'clave-vpn', 'clave-samba', 'otp', 'perfil', 'editar', 'cambiar-area', 'habilitar', 'deshabilitar', 'rotar',
                'eliminar', 'remoto-dar', 'remoto-quitar')
    PREFIJOS = ('admin-',)

    def __init__(self, **kw):
        super().__init__(**kw)
        self._columnas = None
        self._temporizador = None
        self._pedir_foco = False

    # ---------------------------------------------------------------- estructura
    def lista(self):
        yield Input(placeholder='Buscar por usuario o área   ( / )', id='filtro', compact=True)
        yield fila('', ('Nuevo usuario', 'nueva', 'primary'))
        yield DataTable(id='tabla-personas', zebra_stripes=True, cursor_type='row')
        yield Static('Enter o clic abre la ficha', classes='nota')

    def detalle(self):
        yield Static('Elija un usuario de la lista.', id='ficha-vacio', classes='nota')
        with Vertical(id='ficha'):
            yield volver('‹ Usuarios')
            yield Static(id='ficha-nombre', classes='persona')
            yield Static(id='ficha-datos', classes='despues')
            yield bloque('f-remoto', Static(id='est-remoto'),
                         bloque('remoto-si', fila('', ('Nueva clave VPN', 'clave-vpn'), ('Nuevo QR', 'otp'), ('Perfil VPN', 'perfil'))),
                         bloque('remoto-no', fila('', ('Dar acceso remoto', 'remoto-dar'))), titulo='Acceso remoto')
            yield bloque('f-carpetas', fila('', ('Nueva clave de carpetas', 'clave-samba')), titulo='Carpetas')
            yield bloque('f-cuenta', fila('', ('Editar datos', 'editar'), ('Cambiar de área', 'cambiar-area')), titulo='Cuenta')
            yield bloque('f-admin', Static(id='est-admin'),
                         bloque('admin-no', fila('', ('Crear cuenta de administración', 'admin-crear'))),
                         bloque('admin-si', fila('', ('Nueva clave de administración', 'admin-clave'))), titulo='Administración')
            yield bloque('f-apagada', Static('Este usuario no puede entrar a la VPN ni a las carpetas.'),
                         fila('', ('Devolver acceso', 'habilitar', 'primary')), titulo='Sin acceso')
            # Todo lo delicado en un solo lugar, al final y cerrado: cada acción a la vista, sin pasar por un menú intermedio.
            yield Collapsible(fila('', ('Quitar acceso remoto', 'remoto-quitar'), ('Dar de baja', 'deshabilitar')),
                              fila('', ('Renovar perfil VPN', 'rotar'), ('Eliminar usuario', 'eliminar')),
                              Vertical(fila('', ('Eliminar la cuenta de administración', 'admin-eliminar')), id='del-admin'),
                              title='Zona delicada', collapsed=True, id='f-delicado')

    # ---------------------------------------------------------------- lista
    def pintar(self):
        self.pintar_tabla()
        self.pintar_vacio()

    def pintar_vacio(self):
        hay = bool(self.app.usuario) and self.app.usuario in {x['usuario'] for x in self.app.lista}
        self.query_one('#ficha').display = hay
        self.query_one('#ficha-vacio').display = not hay

    def pintar_tabla(self):
        a = self.app
        t = self.query_one('#tabla-personas', DataTable)
        ancho = self.ancho
        if self._columnas != ancho:     # en la lista angosta (con detalle al lado) sobran columnas
            self._columnas = ancho
            t.clear(columns=True)
            t.add_columns(*(('Usuario', 'Área', 'Remoto', 'Estado') if ancho else ('Usuario', 'Área', 'Acceso remoto', 'Situación', 'Clave vence')))
        buscar = self.query_one('#filtro', Input).value.strip().lower()
        pos, ok, mal = t.cursor_row, a.tono('success'), a.tono('error')
        t.clear()
        for p in a.lista:
            if buscar in f'{p["usuario"]} {p["rol"]}'.lower():
                remoto = Text('Sí', style=f'bold {ok}') if p['ip_vpn'] != '-' else Text('No', style='dim')
                estado = Text('Activa', style=ok) if p['estado'] == 'activo' else Text('Sin acceso', style=f'bold {mal}')
                t.add_row(p['usuario'], p['rol'], remoto, estado, *([] if ancho else [p['clave_vence']]), key=p['usuario'])
        if t.row_count:     # el cursor sigue a la persona elegida (no a la posición): si la lista cambia, no salta a otra
            try:
                t.move_cursor(row=t.get_row_index(a.usuario) if a.usuario else min(pos, t.row_count - 1))
            except Exception:
                t.move_cursor(row=min(pos, t.row_count - 1))

    def on_input_changed(self, e):
        if e.input.id == 'filtro':
            e.stop()
            self.pintar_tabla()

    def on_data_table_row_highlighted(self, e):
        if e.data_table.id != 'tabla-personas' or e.row_key is None or e.row_key.value is None:
            return
        e.stop()
        if self._temporizador is not None:      # un cursor más nuevo anula el pendiente (si no, al repintar la lista podía ganar uno viejo)
            self._temporizador.stop()
            self._temporizador = None
        if self.app.seccion() != 'personas':    # la tabla se rellena también cuando no se ve: no hay que pedir fichas por eso
            return
        if self.ancho and e.row_key.value != self.app.usuario:      # al lado de la lista, la ficha sigue al cursor
            self._temporizador = self.set_timer(0.15, lambda k=e.row_key.value: self.seguir(k))

    def seguir(self, clave):
        """Pasados 0,15 s del último movimiento: la ficha pasa a quien siga en el cursor (si el cursor ya se movió o la lista cambió, no hace nada)."""
        t = self.query_one('#tabla-personas', DataTable)
        if t.row_count and t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value == clave and clave != self.app.usuario:
            self.elegir(clave, foco=False)

    def on_data_table_row_selected(self, e):
        if e.data_table.id != 'tabla-personas':     # las otras tablas se eligen con el cursor y los botones
            return
        e.stop()
        self.elegir(e.row_key.value, foco=True)

    def elegir(self, usuario, foco):
        self.app.usuario = usuario
        self._pedir_foco = foco
        if foco or not self.ancho:      # al lado de la lista, seguir el cursor no «entra» a la ficha
            self.ver_detalle()
        self.app.lanzar(self.pintar_ficha(), exclusive=True, group='ficha')

    def enfocar_lista(self):
        self.query_one('#tabla-personas', DataTable).focus()

    def alinear(self):
        """Al entrar a Usuarios en modo ancho, la ficha muestra de una vez a quien está en el cursor (se llama solo al entrar, no en los reintentos de foco)."""
        if self.ancho and not self.en_detalle:
            t = self.query_one('#tabla-personas', DataTable)
            if t.row_count:
                clave = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
                if clave != self.app.usuario:
                    self.elegir(clave, foco=False)

    def puede_atras(self):
        return self.query_one('#filtro', Input).has_focus or super().puede_atras()

    def atras(self):
        if self.query_one('#filtro', Input).has_focus:     # Esc en el buscador devuelve el foco a la lista
            self.enfocar_lista()
            return True
        return super().atras()

    # ---------------------------------------------------------------- ficha
    async def pintar_ficha(self):
        a = self.app
        u = a.usuario
        p = await a.pedir(d.persona, u)
        if p is None or u != a.usuario:     # no existe (ya eliminada) o se eligió a otra mientras se leía
            if p is None:
                self.ver_lista()
                a.usuario = ''
                await a.recargar('personas', 'claves')
            return
        a.persona_actual = p
        self.pintar_vacio()
        self.query_one('#ficha-nombre', Static).update(f'{escape(p.get("name", ""))} ({escape(u)})')
        activa = p['status'] == 'active'
        self.query_one('#ficha-datos', Static).update(
            f'{escape(p["role"])} · {escape(p.get("email", "-"))} · {"activa" if activa else "sin acceso"}')
        remoto = p.get('vpn') == 'yes'
        fijo = p['role'] in K.FIJOS
        for ident in ('f-remoto', 'f-carpetas', 'f-cuenta', 'f-delicado'):
            self.query_one('#' + ident).display = activa
        self.query_one('#f-apagada').display = not activa
        admin = p.get('admin', 'no')
        tiene_admin = activa and remoto and p['role'] == K.ROL_ADMIN
        self.query_one('#f-admin').display = tiene_admin
        self.query_one('#del-admin').display = tiene_admin and admin != 'no'
        self.query_one('#est-admin', Static).update(
            'Cuenta: ' + (f'[b]{escape(admin)}[/] · la clave vence el {escape(p.get("admin_password_expires", "-"))}' if admin != 'no' else 'no tiene'))
        self.query_one('#admin-si').display = admin != 'no'
        self.query_one('#admin-no').display = admin == 'no'
        self.boton('cambiar-area').display = len(a.roles) > 1
        self.query_one('#est-remoto', Static).update(
            (f'[b {a.tono("success")}]Activo[/] · desde ' + p['ip'] if remoto else '[dim]Sin acceso remoto[/]') + (' (siempre, por su área)' if fijo else ''))
        self.query_one('#remoto-si').display = remoto
        self.query_one('#remoto-no').display = activa and not remoto
        self.boton('remoto-quitar').display = remoto and not fijo
        if self._pedir_foco:
            self._pedir_foco = False
            self.call_after_refresh(self.enfocar_detalle)

    def boton(self, nombre):
        return next(b for b in self.query('Button') if b.name == nombre)

    # ---------------------------------------------------------------- acciones
    async def hacer(self, accion):
        a = self.app
        u = a.usuario
        p = getattr(a, 'persona_actual', {})
        quien = f'{p.get("name", u)} ({u})'
        if accion == 'nueva':
            return await self.alta()
        if accion in ('clave-vpn', 'clave-samba', 'otp'):
            orden, texto = {'clave-vpn': ('passwd', 'Se crea una clave VPN nueva. La anterior deja de servir.'),
                            'clave-samba': ('smb-passwd', 'Se crea una clave nueva para las carpetas. La anterior deja de servir.'),
                            'otp': ('otp-reset', 'Se crea un código QR nuevo. El del teléfono actual deja de servir.')}[accion]
            if await a.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await a.cambiar(u, orden, u)
        elif accion == 'perfil':
            # no cambia llaves ni claves: vuelve a armar el mismo perfil y lo ofrece para copiar
            await a.cambiar(u, 'profile', u, quien=quien)
        elif accion == 'editar':
            v = await a.push_screen_wait(Formulario(f'Editar a {quien}', [
                Campo('nombre', 'Nombre completo', p.get('name', '')),
                Campo('correo', 'Correo', p.get('email', ''), validar=lambda x: None if K.CORREO.fullmatch(x) else 'El correo no es válido.')],
                validar=lambda v: None if v['nombre'] and K.CORREO.fullmatch(v['correo']) else 'Falta el nombre o el correo no es válido.'))
            if v:
                await a.cambiar(u, 'edit', u, stdin=f'{v["nombre"]}\n{v["correo"]}\n')
        elif accion == 'cambiar-area':
            nuevo = await a.push_screen_wait(Elegir(f'Nueva área de {quien}', [(r, r) for r in a.roles if r != p.get('role')],
                                                    'Cambia las carpetas a las que tiene acceso.'))
            if nuevo and await a.push_screen_wait(Confirmar('Confirmar', f'Pasa de {p.get("role")} a {nuevo}.', persona=quien)):
                extra = ['--vpn', 'yes'] if p.get('vpn') == 'yes' and a.roles[nuevo]['vpn'] == 'con_opcion' else []
                await a.cambiar(u, 'setrole', u, nuevo, *extra, quien=quien)
        elif accion in ('deshabilitar', 'habilitar'):
            texto = ('Se da de baja: no podrá entrar a la VPN ni a las carpetas. Sus archivos se conservan y se puede revertir con «Devolver acceso».' if accion == 'deshabilitar'
                     else 'Vuelve a poder entrar a la VPN y a las carpetas.')
            if await a.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await a.cambiar(u, 'disable' if accion == 'deshabilitar' else 'enable', u, quien=quien)
        elif accion == 'rotar':
            if await a.push_screen_wait(Confirmar('Confirmar', 'Se revoca el perfil VPN actual y se crea uno nuevo.', persona=quien)):
                await a.cambiar(u, 'key-rotate', u, quien=quien)
        elif accion == 'eliminar':
            if await a.push_screen_wait(Confirmar('Eliminar al usuario', 'Se borra su cuenta y su acceso. Sus archivos pasan a la carpeta de archivo.',
                                                  escribir=u, aceptar='Eliminar', persona=quien)):
                if await a.cambiar(u, 'del', u, quien=quien):
                    a.usuario = ''
                    self.ver_lista()
                    self.pintar_vacio()
                    self.enfocar_lista()
        elif accion.startswith('admin-'):
            await self.administracion(accion)
        elif accion in ('remoto-dar', 'remoto-quitar'):
            dar = accion == 'remoto-dar'
            texto = ('Podrá entrar a los archivos desde fuera de la oficina. Se le entregan clave y QR.' if dar
                     else 'Dejará de poder entrar desde fuera. Sus archivos en la oficina no cambian.')
            if await a.push_screen_wait(Confirmar('Confirmar', texto, persona=quien)):
                await a.cambiar(u, 'vpn-add' if dar else 'vpn-del', u)

    async def administracion(self, accion):
        """Cuenta de administración (adm-…) del usuario de la ficha: crear, clave nueva, eliminar."""
        a = self.app
        u, p = a.usuario, a.persona_actual
        quien, adm = f'{p.get("name", u)} ({u})', 'adm-' + u
        if accion == 'admin-crear':
            v = await a.push_screen_wait(Formulario(
                f'Cuenta de administración de {quien}', [Campo('llave', 'Llave pública SSH (una línea, ssh-ed25519 ...)', ayuda='La genera el usuario con ssh-keygen -t ed25519; se pega la línea del archivo .pub')],
                nota=f'Se crea {adm}: sudo, entrada por SSH con esa llave y usuario del panel web. Se entrega una clave que se muestra una sola vez.',
                validar=lambda v: None if re.fullmatch(r'(ssh-ed25519|sk-ssh-ed25519@openssh\.com) \S+( .*)?', v['llave'])
                else 'Pegue la línea completa de la llave pública (empieza con ssh-ed25519).', aceptar='Crear la cuenta'))
            if not v or not await a.push_screen_wait(Confirmar('Crear la cuenta de administración', f'Se crea {adm}.\n\n{K.AVISO_WEBMIN}',
                                                               persona=quien, aceptar='Crear la cuenta')):
                return
            # la herramienta lee la llave de un archivo: temporal privado (0600), que se borra al terminar
            with tempfile.NamedTemporaryFile('w', suffix='.pub', delete=False) as f:
                f.write(v['llave'] + '\n')
            try:
                await a.cambiar(u, 'admin-add', u, '--pubkey', f.name, quien=quien)
            finally:
                os.unlink(f.name)
        elif accion == 'admin-clave':
            if await a.push_screen_wait(Confirmar('Confirmar', f'Se crea una clave de administración nueva para {adm}. La anterior deja de servir.', persona=quien)):
                await a.cambiar(u, 'admin-passwd', u, quien=quien)
        elif accion == 'admin-eliminar':
            if await a.push_screen_wait(Confirmar(
                    'Eliminar la cuenta de administración', f'Se borran {adm}, su carpeta, su llave SSH y su usuario del panel web. La cuenta diaria de {u} no cambia.\n\n{K.AVISO_WEBMIN}',
                    escribir=adm, aceptar='Eliminar la cuenta', persona=quien)):
                await a.cambiar(u, 'admin-del', u, quien=quien, forzar=(
                    'Última cuenta de administración', 'Si sigue, el servidor se queda sin administradores: solo servirá la consola del servidor.', adm))

    async def alta(self):
        a = self.app
        if 'roles' not in a.cargadas:       # con «n» o desde la paleta se puede llegar antes de que terminen de leerse las áreas
            await a.cargar('roles')
        areas =[(r, r if r in K.FIJOS else f'{r} (área)') for r in a.roles]
        if not areas:
            return await a.push_screen_wait(Texto('Nuevo usuario', 'No hay áreas ni roles definidos todavía.'))
        usados = set(await a.pedir(d.nombres_usados) or [])  # el servidor guarda también los eliminados: sus nombres no se reutilizan

        def usuario_ok(x):      # se avisa junto al campo mientras se escribe, y otra vez al enviar
            if not K.USUARIO.fullmatch(x):
                return 'El usuario va en minúsculas y números, de 3 a 20 caracteres, y empieza con letra.'
            if x in usados:
                return f'«{x}» ya se usó (los nombres de usuarios eliminados no se reutilizan). Pruebe otro, p. ej. {x}2.'

        def validar(v):
            if usuario_ok(v['usuario']):
                return usuario_ok(v['usuario'])
            if not v['nombre']:
                return 'Falta el nombre completo.'
            if not K.CORREO.fullmatch(v['correo']):
                return 'El correo no es válido.'
        v = await a.push_screen_wait(Formulario('Nuevo usuario', [
            Campo('usuario', 'Usuario', validar=usuario_ok), Campo('nombre', 'Nombre completo'),
            Campo('correo', 'Correo', validar=lambda x: None if K.CORREO.fullmatch(x) else 'El correo no es válido.'),
            Campo('area', 'Área o rol', tipo='opciones', opciones=areas),
            Campo('remoto', '¿Podrá entrar desde fuera?', tipo='marca', ayuda='Solo cuenta para áreas; sistemas y dirección siempre pueden.')],
            validar=validar, aceptar='Crear'))
        if v:
            extra = ['--vpn', 'yes'] if v['remoto'] and a.roles[v['area']]['vpn'] == 'con_opcion' else []
            if await a.cambiar(v['usuario'], 'add', v['usuario'], '--role', v['area'], *extra,
                               stdin=f'{v["nombre"]}\n{v["correo"]}\n') is None:
                return      # la herramienta lo rechazó (p. ej. nombre ya usado): no hay ficha que abrir
            a.usuario = v['usuario']
            self.ver_detalle()
            self.pintar_tabla()         # el cursor pasa al usuario nuevo ya (antes de leer su ficha, que tarda)
            await self.pintar_ficha()

"""Servidor: lista de ajustes (con su estado a la vista) y, al lado o al abrirla, el panel de cada uno.
Cada panel trae sus textos largos en un «Cómo funciona» plegado, para que los datos y los botones queden a la vista en 24 filas."""
import re

from rich.markup import escape
from rich.text import Text
from textual.widgets import Collapsible, ContentSwitcher, DataTable, OptionList, Static
from textual.widgets.option_list import Option

import constantes as K
import datos as d
from ventanas import Campo, Confirmar, Elegir, Formulario, Texto

from .base import Maestro, Vista, bloque, fila, volver


class Ajuste(Vista):
    clave, titulo, ayuda = '', '', ''

    def compose(self):
        yield volver('‹ Servidor')
        yield Static(self.titulo, classes='titulo-pagina')
        if self.ayuda:
            yield Collapsible(Static(self.ayuda, classes='nota'), title='Cómo funciona', collapsed=True, classes='ayuda-col')
        yield from self.cuerpo()

    def cuerpo(self):
        yield from ()

    def resumen(self):
        return '-'

    def atras(self):
        s = self.app.query_one(Servidor)
        s.ver_lista()
        s.call_after_refresh(s.enfocar_lista)
        return True

    def boton(self, nombre):
        return next(b for b in self.query('Button') if b.name == nombre)


# ------------------------------------------------------------------------------------------------ acceso desde internet
class Internet(Ajuste):
    clave, titulo = 'internet', 'Acceso desde internet (teletrabajo)'
    ayuda = ('Apagado, la VPN solo se usa desde la oficina. Encendido, los usuarios con VPN también entran desde su casa o el celular. '
             'SSH, el panel web y las carpetas siguen cerrados a internet.\n\n[b]Antes de activar[/]\nEn el router: reenviar el puerto UDP 1194 a la IP del servidor.\n'
             'Con un nombre de dominio, el servidor avisa su IP al DNS cada 5 minutos (URL de actualización del servicio DNS).\nCon IP fija no hace falta URL.')
    PREFIJOS = ('internet-',)

    def cuerpo(self):
        yield Static(id='internet', classes='despues')
        yield bloque('int-apagado', fila(' ', ('Activar', 'internet-activar', 'primary')))
        yield bloque('int-activo', fila(' ', ('Cambiar', 'internet-activar'), ('Actualizar ahora', 'internet-actualizar'),
                                        ('Apagar', 'internet-apagar', 'error')))

    def resumen(self):
        i = self.app.internet
        return (f'Activo: {i.get("direccion")}' if i.get('acceso_internet') == 'si' else 'Apagado') if i else '-'

    def pintar(self):
        i = self.app.internet
        activo = i.get('acceso_internet') == 'si'
        self.query_one('#internet', Static).update(
            f'Estado: [b]{"encendido" if activo else "apagado"}[/]\n' +
            (f'Dirección: {escape(i.get("direccion", ""))}\nActualización del DNS: {i.get("actualizador")}\n'
             f'Puerto de la VPN desde internet: {i.get("puerto_1194_desde_internet")}\n' if activo else '') +
            f'Los perfiles apuntan a: {escape(i.get("perfiles_apuntan_a", "-"))}')
        self.query_one('#int-apagado').display = not activo
        self.query_one('#int-activo').display = activo

    async def hacer(self, accion):
        a = self.app
        if accion == 'internet-activar':
            v = await a.push_screen_wait(Formulario('Acceso desde internet', [
                Campo('direccion', 'Dirección (dominio o IP pública fija)', a.internet.get('direccion', '')),
                Campo('url', 'URL de actualización (solo con dominio; opcional)', ayuda='Se guarda como clave: no se muestra después.', tipo='secreto')],
                aceptar='Continuar', validar=lambda v: None if v['direccion'] else 'Falta la dirección.'))
            if v and await a.push_screen_wait(Confirmar(
                    'Activar el acceso desde internet', f'Dirección: {v["direccion"]}\nLa VPN aceptará conexiones desde internet (puerto UDP 1194). '
                    'SSH, el panel web y las carpetas siguen cerrados.')):
                await a.aplicar('wv-internet', 'activar', v['direccion'], *(['-'] if v['url'] else []),
                                stdin=v['url'] + '\n' if v['url'] else '', json_=False, aviso='Acceso desde internet activado.')
        elif accion == 'internet-apagar':
            if await a.push_screen_wait(Confirmar('Apagar el acceso desde internet', 'La VPN volverá a aceptar solo la red de la oficina. '
                                                  'Quienes trabajan desde fuera dejarán de poder entrar.', aceptar='Apagar')):
                await a.aplicar('wv-internet', 'desactivar', json_=False, aviso='Acceso desde internet apagado.')
        elif accion == 'internet-actualizar':
            await a.aplicar('wv-internet', 'actualizar', json_=False, aviso='Aviso de IP enviado al DNS.')


# ------------------------------------------------------------------------------------------------ correo
class Correo(Ajuste):
    clave, titulo = 'correo', 'Correo de avisos'
    ayuda = ('Los avisos salen siempre cifrados, por una cuenta de correo que usted elige. Gmail sirve con una «contraseña de aplicación» '
             '(exige verificación en dos pasos). Con «Otro servidor (SMTP)» puede usar el de su empresa u otro proveedor: servidor, puerto 587 '
             '(STARTTLS) o 465 (SSL/TLS), y la contraseña de esa cuenta. Outlook.com personal ya no acepta contraseña por SMTP: no sirve.')
    PREFIJOS = ('correo',)

    def cuerpo(self):
        yield Static(id='correo', classes='despues')
        yield fila('', ('Configurar', 'correo', 'primary'), ('Contraseña', 'correo-clave'), ('Enviar prueba', 'correo-prueba'))

    def resumen(self):
        c = self.app.accesos.get('correo', {})
        return ('Activo' if c.get('enabled') else 'Apagado') if c else '-'

    def pintar(self):
        ac = self.app.accesos
        c = ac.get('correo', {})
        self.query_one('#correo', Static).update(
            f'Estado: [b]{"encendido" if c.get("enabled") else "apagado"}[/]\n'
            f'Servicio: {"Gmail" if c.get("preset", "google") == "google" else "Otro servidor"} '
            f'({c.get("host") or "smtp.gmail.com"}:{c.get("port")}, {"SSL/TLS" if c.get("security") == "ssl" else "STARTTLS"})\n'
            f'Cuenta que envía: {escape(c.get("user") or "-")}\n'
            f'Reciben los avisos: {escape(", ".join(c.get("recipients", [])) or "nadie todavía")}\n'
            f'Contraseña guardada: {"sí" if ac.get("clave_correo_guardada") else "no"}' if c else '-')

    async def hacer(self, accion):
        a = self.app
        if accion == 'correo':
            c = a.accesos.get('correo', {})

            def validar(v):
                if v['preset'] == 'other':
                    if not re.fullmatch(r'[A-Za-z0-9.-]+', v['host']):
                        return 'Escriba el servidor SMTP del proveedor, por ejemplo smtp.miempresa.cl.'
                    if not v['port'].isdigit() or not 0 < int(v['port']) < 65536:
                        return 'El puerto es un número entre 1 y 65535 (587 con STARTTLS, 465 con SSL).'
                return None
            v = await a.push_screen_wait(Formulario('Correo de avisos', [
                Campo('enabled', '¿Enviar avisos por correo?', tipo='marca', valor=c.get('enabled', False)),
                Campo('preset', 'Servicio de correo', c.get('preset', 'google'), tipo='opciones',
                      opciones=[('google', 'Gmail'), ('other', 'Otro servidor (SMTP)')],
                      ayuda='Gmail ya trae servidor y puerto. Con «Otro servidor» se habilitan los tres campos siguientes.'),
                Campo('user', 'Cuenta que envía', c.get('user', ''), ayuda='La dirección completa, por ejemplo avisos@gmail.com'),
                Campo('host', 'Servidor SMTP', c.get('host', '') if c.get('preset') == 'other' else '', ayuda='smtp.miempresa.cl', solo_si=('preset', 'other')),
                Campo('port', 'Puerto', c.get('port', 587) if c.get('preset') == 'other' else 587, tipo='numero', solo_si=('preset', 'other')),
                Campo('security', 'Cifrado', c.get('security', 'starttls'), tipo='opciones',
                      opciones=[('starttls', 'STARTTLS (puerto 587)'), ('ssl', 'SSL/TLS (puerto 465)')], solo_si=('preset', 'other')),
                Campo('recipients', 'Quién recibe los avisos', ', '.join(c.get('recipients', [])), ayuda='Varios correos separados por coma.')],
                validar=validar, aceptar='Guardar'))
            if v:  # una sola llamada: la herramienta valida el conjunto y guarda todo o nada
                pares = [f'preset={v["preset"]}', f'user={v["user"]}', f'recipients={v["recipients"]}', f'enabled={"true" if v["enabled"] else "false"}']
                if v['preset'] == 'other':      # con Gmail el servidor, el puerto y el cifrado los pone la herramienta
                    pares += [f'host={v["host"]}', f'port={v["port"]}', f'security={v["security"]}']
                await a.aplicar('wv-access', 'set', 'mail', *pares, '--apply', aviso='Correo guardado.')
        elif accion == 'correo-clave':
            v = await a.push_screen_wait(Formulario('Contraseña del correo', [Campo('clave', 'Contraseña de la cuenta', tipo='secreto', ayuda='En Gmail: una contraseña de aplicación.')],
                                                    validar=lambda v: None if v['clave'] else 'Escriba la contraseña.', aceptar='Guardar'))
            if v:
                await a.aplicar('wv-access', 'set-password', stdin=v['clave'] + '\n', aviso='Contraseña guardada.')
        elif accion == 'correo-prueba':
            await a.aplicar('wv-access', 'test-mail', aviso='Correo de prueba enviado: revise la bandeja.')


# ------------------------------------------------------------------------------------------------ horario y feriados
class Horario(Ajuste):
    clave, titulo, ayuda = 'horario', 'Horario laboral y feriados', 'Los accesos fuera de este horario se avisan por correo y salen marcados en Vigilancia.'
    ACCIONES = ('horario', 'feriado-mas', 'feriado-menos')

    def cuerpo(self):
        yield Static(id='horario', classes='despues')
        yield fila('', ('Cambiar horario', 'horario', 'primary'))
        yield Static('Feriados', classes='bloque')
        yield DataTable(id='tabla-feriados', cursor_type='row')
        yield fila('', ('Agregar', 'feriado-mas'), ('Quitar elegido', 'feriado-menos'))

    def resumen(self):
        a = self.app.accesos.get('acceso', {})
        return f'{a.get("start")} a {a.get("end")}' if a else '-'

    def pintar(self):
        a = self.app.accesos.get('acceso', {})
        self.query_one('#horario', Static).update(
            f'Días: {", ".join(K.DIAS.get(x, x) for x in a.get("workdays", []))}\nDe {a.get("start")} a {a.get("end")}\n'
            f'Revisión de accesos cada {a.get("interval_minutes")} minutos' if a else '-')
        t = self.query_one('#tabla-feriados', DataTable)
        if not t.columns:
            t.add_columns('Fecha', 'Feriado')
        t.clear()
        for dia, nombre in self.app.feriados.items():
            t.add_row(dia, nombre, key=dia)

    async def hacer(self, accion):
        a = self.app
        if accion == 'horario':
            h = a.accesos.get('acceso', {})

            def validar(v):
                if not (K.HORA.fullmatch(v['start']) and K.HORA.fullmatch(v['end'])):
                    return 'Las horas van como HH:MM, por ejemplo 08:00.'
                if v['start'] >= v['end']:
                    return 'La hora de inicio debe ser anterior a la de término.'
                if not all(x in K.DIAS for x in re.split(r'[,\s]+', v['dias']) if x) or not v['dias']:
                    return 'Días: ' + ', '.join(K.DIAS) + ' (separados por coma).'
            v = await a.push_screen_wait(Formulario('Horario laboral', [
                Campo('start', 'Desde', h.get('start', ''), tipo='hora'), Campo('end', 'Hasta', h.get('end', ''), tipo='hora'),
                Campo('dias', 'Días', ','.join(h.get('workdays', [])), ayuda=', '.join(K.DIAS))], validar=validar, aceptar='Guardar'))
            if v:
                await a.aplicar('wv-access', 'set', 'access', f'start={v["start"]}', f'end={v["end"]}', f'workdays={v["dias"]}',
                                '--apply', aviso='Horario guardado.')
        elif accion == 'feriado-mas':
            v = await a.push_screen_wait(Formulario('Nuevo feriado', [Campo('dia', 'Fecha', tipo='fecha'), Campo('nombre', 'Nombre')],
                                                    validar=lambda v: None if re.fullmatch(r'\d{4}-\d\d-\d\d', v['dia']) and v['nombre']
                                                    else 'Escriba la fecha como AAAA-MM-DD y un nombre.', aceptar='Agregar'))
            if v:
                await a.aplicar('wv-access', 'holiday', 'add', v['dia'], v['nombre'])
        elif accion == 'feriado-menos':
            t = self.query_one('#tabla-feriados', DataTable)
            if not t.row_count:
                return a.notify('No hay feriados.', severity='warning')
            dia = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
            if await a.push_screen_wait(Confirmar('Quitar feriado', f'{dia}  {a.feriados.get(dia, "")}', aceptar='Quitar')):
                await a.aplicar('wv-access', 'holiday', 'del', dia)


# ------------------------------------------------------------------------------------------------ certificado
class Certificado(Ajuste):
    clave, titulo = 'certificado', 'Certificado de la VPN'
    ayuda = ('Es la «cédula» con la que el servidor se identifica ante los celulares y computadores. Vence cada cierto tiempo; para renovarlo '
             'sin cortar a nadie se prepara uno nuevo, se entrega a cada usuario y recién entonces se cambia.')
    PREFIJOS = ('cert-',)

    def cuerpo(self):
        yield Static(id='cert', classes='despues')
        yield bloque('cert-nada', fila(' ', ('Preparar certificado nuevo', 'cert-preparar', 'primary')))
        yield bloque('cert-siguiente', fila(' ', ('Marcar entregado', 'cert-entregado'), ('Cambiar ahora', 'cert-cambiar', 'primary'),
                                            ('Descartar', 'cert-descartar', 'error')))
        yield bloque('cert-anterior', fila(' ', ('Cerrar el cambio', 'cert-cerrar', 'primary'), ('Deshacer el cambio', 'cert-deshacer', 'error')))
        yield Static(id='cert-ayuda', classes='nota')

    def resumen(self):
        c = self.app.certificado
        return {'vigente': 'Vigente', 'por_vencer': 'Por vencer', 'vencido': 'Vencido'}[c['certificado']] if c else '-'

    def pintar(self):
        c = self.app.certificado
        if not c:
            return self.query_one('#cert', Static).update('-')
        sig, ant = c['siguiente'], 'anterior_huella' in c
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

    async def hacer(self, accion):
        a = self.app
        c = a.certificado
        if accion == 'cert-preparar':
            if await a.push_screen_wait(Confirmar(
                    'Preparar el certificado nuevo', 'Se crea un certificado nuevo y se regeneran los perfiles de todos los usuarios para que '
                    'confíen en el actual y en el nuevo. El servidor sigue usando el actual: nadie se corta.', aceptar='Preparar')):
                await self.cert_hacer('preparar', titulo='Certificado nuevo preparado')
        elif accion == 'cert-entregado':
            cual = await a.push_screen_wait(Elegir('¿A quién ya se le entregó el perfil nuevo?', [('*', 'A todas las que faltan')] + [(u, u) for u in c['pendientes']]))
            if cual:
                await self.cert_hacer('entregado', *(c['pendientes'] if cual == '*' else [cual]))
        elif accion == 'cert-cambiar':
            if await a.push_screen_wait(Confirmar(
                    'Cambiar el certificado del servidor', 'El servidor pasa a usar el certificado nuevo y OpenVPN se reinicia: las sesiones '
                    'VPN se cortan unos segundos. El anterior queda de respaldo hasta cerrar el cambio.', escribir='CAMBIAR', aceptar='Cambiar')):
                await self.cert_hacer('cambiar', titulo='Certificado cambiado', forzar=(
                    'Faltan perfiles por entregar', 'Esos usuarios perderán la VPN hasta recibir el perfil nuevo.', 'CAMBIAR'))
        elif accion == 'cert-descartar':
            if await a.push_screen_wait(Confirmar('Descartar el certificado nuevo', 'Los perfiles ya entregados siguen funcionando; se regeneran con una sola huella.',
                                                  aceptar='Descartar')):
                await self.cert_hacer('descartar')
        elif accion == 'cert-deshacer':
            if await a.push_screen_wait(Confirmar('Deshacer el cambio', 'Se vuelve al certificado anterior y OpenVPN se reinicia: las sesiones VPN se cortan unos segundos (el nuevo se descarta).',
                                                  escribir='DESHACER', aceptar='Deshacer')):
                await self.cert_hacer('deshacer')
        elif accion == 'cert-cerrar':
            if await a.push_screen_wait(Confirmar('Cerrar el cambio', 'Se quita la huella vieja de los perfiles y se borra la copia anterior: ya no se podrá deshacer.',
                                                  aceptar='Cerrar')):
                await self.cert_hacer('cerrar')

    async def cert_hacer(self, orden, *nombres, titulo='', forzar=None):
        r = await self.app.cambiar('', 'cert', orden, *nombres, forzar=forzar)
        if r and titulo:
            await self.app.push_screen_wait(Texto(titulo, '\n'.join(r['salida'])))


# ------------------------------------------------------------------------------------------------ red
class Red(Ajuste):
    clave, titulo = 'red', 'Red del servidor'
    ayuda = ('Dirección fija del servidor en la oficina, router y DNS. Tras un cambio se puede entrar solo desde la red nueva. Es el ajuste más '
             'delicado: un dato mal puesto deja al servidor fuera de alcance. Por eso la herramienta rechaza lo peligroso, hay que escribir '
             'CAMBIAR RED y, si nadie confirma desde una conexión nueva a tiempo, la red anterior vuelve sola.')
    PREFIJOS = ('red-',)

    def cuerpo(self):
        yield Static(id='red', classes='despues')
        yield bloque('red-normal', fila(' ', ('Cambiar la red', 'red-cambiar', 'primary')))
        yield bloque('red-pendiente', fila(' ', ('Confirmar el cambio', 'red-confirmar', 'primary')))
        yield Static(id='red-ayuda', classes='nota')

    def resumen(self):
        r = self.app.red
        return ('Cambio sin confirmar' if r.get('pending') else r.get('address', '-')) if r else '-'

    def pintar(self):
        r = self.app.red
        pendiente = r.get('pending', '')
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

    async def hacer(self, accion):
        a = self.app
        r = a.red
        if accion == 'red-confirmar':
            if await a.push_screen_wait(Confirmar(
                    'Confirmar el cambio de red', 'Solo vale si esta conexión es NUEVA y llegó a la dirección nueva. Al confirmar, el cambio '
                    'queda definitivo y ya no se deshace.', aceptar='Confirmar')):
                salida = await a.aplicar('wv-setip', '--confirmar', json_=False)
                if salida:
                    await a.push_screen_wait(Texto('Cambio confirmado', '\n'.join(salida['salida'])))
            return
        v = await a.push_screen_wait(Formulario('Red del servidor', [
            Campo('direccion', 'Dirección con máscara', r.get('address', ''), ayuda='Por ejemplo 192.168.1.15/24'),
            Campo('router', 'Router (puerta de enlace)', r.get('gateway', '')),
            Campo('dns', 'DNS', r.get('dns', ''), ayuda='Varios separados por coma. Vacío = dejar el actual.'),
            Campo('pc', 'PC de administración (opcional)', r.get('admin_pc', ''), ayuda='Su IP no se bloquea nunca. Vacío = ninguna.')],
            validar=lambda v: None if '/' in v['direccion'] and v['router'] else 'Escriba dirección con máscara (…/24) y router.',
            aceptar='Revisar'))
        if not v:
            return
        datos = (v['direccion'], v['router'], v['dns'].replace(' ', '') or '-', v['pc'] or '-')
        lineas = await a.pedir(d.comprobar_red, *datos, cambio=True)  # la herramienta rechaza lo peligroso sin cambiar nada
        if lineas is None:
            return
        if await a.push_screen_wait(Confirmar(
                'Cambiar la red del servidor', '\n'.join(lineas) + f'\n\nLa conexión actual puede cortarse. Tendrá {K.PLAZO_RED} minutos para entrar '
                'de nuevo por la dirección nueva y confirmar; si no, vuelve la red anterior.', escribir='CAMBIAR RED', aceptar='Aplicar')):
            salida = await a.aplicar('wv-setip', '--aplicar', *datos, json_=False)
            if salida:
                await a.push_screen_wait(Texto('Cambio programado', '\n'.join(salida['salida'])))


# ------------------------------------------------------------------------------------------------ plazos
class Plazos(Ajuste):
    clave, titulo = 'plazos', 'Plazos de vencimiento'
    ayuda = ('Cuánto dura una clave y cuánto antes se avisa que va a vencer (en Inicio y, si está encendido, por correo). Lo mismo para el '
             'certificado de la VPN. Los cambios valen desde ya para las cuentas existentes.')
    ACCIONES = ('plazos-cambiar',)

    def cuerpo(self):
        yield Static(id='plazos', classes='despues')
        yield fila('', ('Cambiar plazos', 'plazos-cambiar', 'primary'))

    def resumen(self):
        c = self.app.plazos.get('claves', {})
        return f'Claves {c["max_days"]} días' if c else '-'

    def pintar(self):
        c, k = self.app.plazos.get('claves', {}), self.app.plazos.get('cert', {})
        self.query_one('#plazos', Static).update(
            f'Las claves duran {c["max_days"]} días y se avisa {c["warn_days"]} días antes.\n'
            f'El certificado de la VPN se avisa {k["warn_days"]} días antes de vencer; el próximo que se cree dura {k["validity_days"]} días.' if c else '-')

    async def hacer(self, accion):
        a = self.app
        c, k = a.plazos['claves'], a.plazos['cert']
        campos = [('claves.max_days', 'Días que dura una clave', c['max_days']), ('claves.warn_days', 'Días de aviso antes de que venza una clave', c['warn_days']),
                  ('cert.warn_days', 'Días de aviso antes de que venza el certificado', k['warn_days']),
                  ('cert.validity_days', 'Días que durará el próximo certificado', k['validity_days'])]
        v = await a.push_screen_wait(Formulario('Plazos de vencimiento', [Campo(n.replace('.', '_'), t, str(x), tipo='numero') for n, t, x in campos],
                                                nota='Solo números. La herramienta revisa los límites y explica si alguno no vale.',
                                                validar=lambda v: None if all(x.isdigit() for x in v.values()) else 'Escriba solo números de días.'))
        if v:  # solo lo que cambió, en una llamada: la herramienta valida el conjunto y guarda todo o nada
            nuevos = [f'{n}={v[n.replace(".", "_")]}' for n, _, x in campos if v[n.replace('.', '_')] != str(x)]
            if not nuevos:
                return a.notify('No cambió ningún plazo.')
            if await a.cambiar('', 'plazos', *nuevos):
                a.notify('Plazos guardados.')


# ------------------------------------------------------------------------------------------------ bloqueos
class Bloqueos(Ajuste):
    clave, titulo = 'bloqueos', 'Bloqueos'
    ayuda = ('Después de varios intentos fallidos el servidor bloquea la dirección IP de quien lo intentó (1 hora) o la cuenta de administración '
             '(15 minutos). Es una protección: levante un bloqueo solo si sabe que fue un error de una persona conocida. Los bloqueos se '
             'levantan solos al cumplirse el plazo.')
    ACCIONES = ('bloqueos-desbloquear', 'bloqueos-actualizar')

    def cuerpo(self):
        yield Static(id='bloqueos', classes='despues')
        yield DataTable(id='tabla-bloqueos', cursor_type='row', zebra_stripes=True)
        yield fila('', ('Desbloquear', 'bloqueos-desbloquear', 'primary'), ('Actualizar', 'bloqueos-actualizar'))

    def filas(self):
        b = self.app.bloqueos
        f = [(f'ip|{x["ip"]}', 'Dirección IP', x['ip'], f'Bloqueada por intentos fallidos en {K.JAULAS.get(x["jaula"], x["jaula"])} (dura 1 hora)')
             for x in b.get('ips', [])]
        return f + [(f'cuenta|{x["cuenta"]}', 'Cuenta de administración', x['cuenta'], f'Bloqueada por claves erróneas; se libera sola en {x["minutos"]} min')
                    for x in b.get('cuentas', [])]

    def resumen(self):
        n = len(self.filas())
        return f'{n} activo(s)' if n else 'Ninguno'

    def pintar(self):
        filas = self.filas()
        self.query_one('#bloqueos', Static).update('' if filas else 'No hay direcciones ni cuentas bloqueadas.')
        t = self.query_one('#tabla-bloqueos', DataTable)
        if not t.columns:
            t.add_columns('Qué', 'Quién', 'Detalle')
        pos = t.cursor_row
        t.clear()
        for clave, que, quien, detalle in filas:
            t.add_row(que, escape(quien), detalle, key=clave)
        t.display = bool(filas)
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    async def hacer(self, accion):
        a = self.app
        if accion == 'bloqueos-actualizar':
            return await a.recargar('bloqueos')
        t = self.query_one('#tabla-bloqueos', DataTable)
        if not t.row_count:
            return a.notify('No hay bloqueos.', severity='warning')
        tipo, _, objetivo = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value.partition('|')
        texto = ('Quien use esa dirección podrá volver a intentar entrar. Si el bloqueo era un ataque, volverá a producirse al fallar de nuevo.'
                 if tipo == 'ip' else 'La cuenta podrá entrar de inmediato con su clave actual. Si la persona la olvidó, cree una clave nueva en su ficha.')
        if await a.push_screen_wait(Confirmar('Levantar el bloqueo', f'{objetivo}\n\n{texto}', aceptar='Desbloquear')):
            await a.aplicar('wv-vpn', 'desbloquear', objetivo, aviso='Bloqueo levantado.')


# ------------------------------------------------------------------------------------------------ integridad de archivos
class Aide(Ajuste):
    clave, titulo = 'aide', 'Integridad de archivos: qué se vigila'
    ayuda = ('Cada día se compara el servidor con una «foto». Aquí se elige qué grupos de archivos entran en la comparación. '
             'Tras cambiar lo vigilado hay que aprobar la foto nueva en Vigilancia.')
    PREFIJOS = ('aide-',)

    def cuerpo(self):
        yield Static(id='aide', classes='despues')
        yield DataTable(id='tabla-grupos', cursor_type='row', zebra_stripes=True)
        yield fila('Grupo', ('Activar / apagar', 'aide-grupo', 'primary'), ('Ver rutas', 'aide-rutas'), ('Agregar ruta', 'aide-ruta-mas'),
                   ('Quitar ruta', 'aide-ruta-menos'))
        yield fila('Otros', ('Exclusiones', 'aide-excl'), ('Hora y comparación', 'aide-hora'), ('Historial', 'aide-historial'))

    def resumen(self):
        a = self.app.aide
        return f'{len([g for g in a["grupos"] if g["activo"]])} de {len(a["grupos"])} grupos' if a else '-'

    def pintar(self):
        a = self.app.aide
        if not a:
            return self.query_one('#aide', Static).update('-')
        base = a['base']
        self.query_one('#aide', Static).update(
            (f'Foto guardada el {base["creada"][:16].replace("T", " ")} por {escape(base["por"])}' if base else 'Todavía no hay foto guardada') +
            f'\nComparación diaria desde las {a["revision_diaria"]["hora"]} (hasta {a["revision_diaria"]["retraso_max_min"]} min después)\n'
            f'La comparación aparece en los avisos de Inicio: {"sí" if a["comparar_en_check"] else "no"}\n'
            f'Rutas excluidas: {len(a["excluidos"])}')
        t = self.query_one('#tabla-grupos', DataTable)
        if not t.columns:
            t.add_columns('Vigilado', 'Grupo', 'Rutas')
        pos = t.cursor_row
        t.clear()
        for g in a['grupos']:
            t.add_row('Sí' if g['activo'] else 'No', g['titulo'], str(len(g['rutas'])), key=g['nombre'])
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def grupo_elegido(self):
        t = self.query_one('#tabla-grupos', DataTable)
        if not t.row_count:
            self.app.notify('No hay grupos.', severity='warning')
            return None
        nombre = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
        return next(g for g in self.app.aide['grupos'] if g['nombre'] == nombre)

    async def hacer(self, accion):
        a = self.app
        ai = a.aide
        aviso = 'Guardado. Falta aprobar la foto nueva en Vigilancia > Revisar y aprobar.'
        if accion == 'aide-historial':
            lineas = await a.pedir(d.historial_aide)
            return await a.push_screen_wait(Texto('Quién actualizó la foto', '\n'.join(lineas or []) or 'Sin registros.')) if lineas is not None else None
        if accion == 'aide-hora':
            h = ai['revision_diaria']
            v = await a.push_screen_wait(Formulario('Hora y comparación', [
                Campo('hora', 'Hora de la comparación diaria', h['hora'], tipo='hora'),
                Campo('retraso', 'Minutos de margen (0 a 720)', str(h['retraso_max_min']), tipo='numero',
                      ayuda='El servidor elige un momento al azar dentro de ese margen.'),
                Campo('check', '¿Mostrar la comparación en los avisos de Inicio?', tipo='marca', valor=ai['comparar_en_check'])],
                validar=lambda v: None if K.HORA.fullmatch(v['hora']) and v['retraso'].isdigit() else 'La hora va como HH:MM y el margen es un número.'))
            if not v:
                return
            nuevos = [x for x, cambio in ((f'daily_time={v["hora"]}', v['hora'] != h['hora']),
                                          (f'random_delay_minutes={v["retraso"]}', v['retraso'] != str(h['retraso_max_min'])),
                                          (f'check_in_wv_check={"true" if v["check"] else "false"}', v['check'] != ai['comparar_en_check'])) if cambio]
            if not nuevos:
                return a.notify('No cambió nada.')
            return await a.aplicar('wv-aide', 'set', *nuevos, '--apply', aviso='Guardado y aplicado.')
        if accion == 'aide-excl':
            op = await a.push_screen_wait(Elegir('Rutas excluidas de la comparación', [('mas', 'Agregar una exclusión'), ('menos', 'Quitar una exclusión')],
                                                 nota='\n'.join(ai['excluidos']) or 'No hay exclusiones.'))
            if op == 'mas':
                v = await a.push_screen_wait(Formulario('Agregar exclusión', [Campo('ruta', 'Ruta que no se compara', ayuda='Empieza con /')],
                                                        validar=lambda v: None if v['ruta'].startswith('/') else 'La ruta empieza con /.'))
                if v:
                    await a.aplicar('wv-aide', 'exclude', 'add', v['ruta'], '--apply', aviso=aviso)
            elif op == 'menos':
                if not ai['excluidos']:
                    return a.notify('No hay exclusiones.', severity='warning')
                ruta = await a.push_screen_wait(Elegir('¿Qué exclusión se quita?', [(x, x) for x in ai['excluidos']]))
                if ruta and await a.push_screen_wait(Confirmar('Quitar exclusión', f'{ruta} volverá a compararse.', aceptar='Quitar')):
                    await a.aplicar('wv-aide', 'exclude', 'del', ruta, '--apply', aviso=aviso)
            return
        g = self.grupo_elegido()
        if not g:
            return
        if accion == 'aide-rutas':
            await a.push_screen_wait(Texto(g['titulo'], '\n'.join(g['rutas']) + ('' if g['activo'] else '\n\n(grupo apagado: no se compara)')))
        elif accion == 'aide-grupo':
            nuevo = 'off' if g['activo'] else 'on'
            if await a.push_screen_wait(Confirmar(
                    ('Dejar de vigilar' if nuevo == 'off' else 'Vigilar') + f': {g["titulo"]}',
                    ('Los cambios en estos archivos ya no se avisarán.' if nuevo == 'off' else 'Estos archivos entran en la comparación diaria.')
                    + '\nDespués hay que aprobar la foto nueva en Vigilancia.', aceptar='Sí')):
                await a.aplicar('wv-aide', 'group', g['nombre'], nuevo, '--apply', aviso=aviso)
        elif accion == 'aide-ruta-mas':
            v = await a.push_screen_wait(Formulario(f'Agregar ruta a {g["titulo"]}', [Campo('ruta', 'Ruta a vigilar', ayuda='Empieza con /. Una carpeta incluye lo que hay dentro.')],
                                                    validar=lambda v: None if v['ruta'].startswith('/') else 'La ruta empieza con /.'))
            if v:
                await a.aplicar('wv-aide', 'path', 'add', g['nombre'], v['ruta'], '--apply', aviso=aviso)
        elif accion == 'aide-ruta-menos':
            ruta = await a.push_screen_wait(Elegir(f'¿Qué ruta se quita de {g["titulo"]}?', [(x, x) for x in g['rutas']]))
            if ruta and await a.push_screen_wait(Confirmar('Quitar ruta', f'{ruta} dejará de vigilarse.', aceptar='Quitar')):
                await a.aplicar('wv-aide', 'path', 'del', g['nombre'], ruta, '--apply', aviso=aviso)


# ------------------------------------------------------------------------------------------------ puntos de restauración
class Restaurar(Ajuste):
    clave, titulo = 'restaurar', 'Puntos de restauración'
    ayuda = ('Una copia de la configuración del servidor (red, cortafuegos, Samba, VPN, SSH, áreas...), no de los archivos de las personas. '
             'Cree un punto antes de un cambio delicado; si algo sale mal, restáurelo. Antes de restaurar se guarda otro punto, así que también '
             'se puede deshacer. Las cuentas y claves de las personas no se tocan.')
    PREFIJOS = ('restaurar-',)

    def cuerpo(self):
        yield Static(id='restaurar', classes='despues')
        yield DataTable(id='tabla-puntos', cursor_type='row', zebra_stripes=True)
        yield fila('', ('Crear punto', 'restaurar-crear', 'primary'), ('Restaurar', 'restaurar-restaurar'), ('Quitar', 'restaurar-quitar'),
                   ('Historial', 'restaurar-historial'))

    def resumen(self):
        r = self.app.restaurar
        return (f'{len(r["puntos"])} punto(s)' if r['puntos'] else 'Ninguno todavía') if r else '-'

    def pintar(self):
        r = self.app.restaurar
        if not r:
            return self.query_one('#restaurar', Static).update('-')
        libre = f'{r["libre_bytes"] // 2**20} MiB libres' if r.get('libre_bytes') is not None else ''
        self.query_one('#restaurar', Static).update(
            f'Se guardan en {escape(r["carpeta"])} ({"disco de datos" if r["disco_de_datos"] else "mismo disco del sistema"}); {libre}. '
            f'Ocupan {r.get("total_bytes", 0) // 1024} KiB en total. Se conservan los {r["conservar"]} más nuevos: al pasar de ese número se borra el más antiguo (queda en el historial).'
            + ('' if r['disco_de_datos'] else '\nAviso: están en el mismo disco del sistema; si ese disco falla, también se pierden. '
               'Con un disco aparte en /srv/samba se guardan allí.'))
        t = self.query_one('#tabla-puntos', DataTable)
        if not t.columns:
            t.add_columns('Fecha', 'Tipo', 'Archivos', 'Tamaño', 'Quién', 'Nota')
        pos = t.cursor_row
        t.clear()
        for x in r['puntos']:
            t.add_row(x['fecha'][:16], 'Antes de restaurar' if x['tipo'] == 'previo' else 'Manual', str(x['archivos']), f'{max(1, x["bytes"] // 1024)} KiB',
                      x['usuario'], escape(x['nota']), key=x['id'])
        if t.row_count:
            t.move_cursor(row=min(pos, t.row_count - 1))

    def punto_elegido(self):
        t = self.query_one('#tabla-puntos', DataTable)
        if not t.row_count:
            self.app.notify('No hay puntos de restauración.', severity='warning')
            return None
        pid = t.coordinate_to_cell_key((t.cursor_row, 0)).row_key.value
        return next(x for x in self.app.restaurar['puntos'] if x['id'] == pid)

    async def hacer(self, accion):
        a = self.app
        if accion == 'restaurar-crear':
            v = await a.push_screen_wait(Formulario('Crear un punto de restauración', [
                Campo('nota', 'Para qué es (opcional)', ayuda='Ej.: antes de cambiar la IP. Hasta 120 caracteres.')],
                validar=lambda v: None if len(v['nota']) <= 120 else 'La nota admite hasta 120 caracteres.', aceptar='Crear'))
            if v is None:
                return
            return await a.aplicar('wv-restaurar', 'crear', *(['--nota', v['nota']] if v['nota'].strip() else []), aviso='Punto creado.')
        if accion == 'restaurar-historial':
            lineas = await a.pedir(d.historial_restaurar)
            return await a.push_screen_wait(Texto('Historial de puntos de restauración', '\n'.join(lineas or []) or 'Sin registros.')) if lineas is not None else None
        x = self.punto_elegido()
        if not x:
            return
        quien = f'{x["fecha"][:16]}, {x["usuario"]}, {x["archivos"]} archivos' + (f'\n«{x["nota"]}»' if x['nota'] else '')
        if accion == 'restaurar-quitar':
            if await a.push_screen_wait(Confirmar('Quitar el punto', f'{quien}\n\nSe borra esta copia. No cambia el servidor.', aceptar='Quitar')):
                await a.aplicar('wv-restaurar', 'quitar', x['id'], aviso='Punto borrado.')
            return
        if await a.push_screen_wait(Confirmar(
                'Restaurar la configuración',
                f'{quien}\n\nSe reinician Samba y OpenVPN (los archivos abiertos y las conexiones VPN se cortan). {K.AVISO_WEBMIN}\n\n'
                f'Se reponen los archivos de configuración de ese momento sobre los actuales: lo que cambió después en ellos se pierde. '
                'Antes se guarda un punto nuevo para poder deshacerlo. No se tocan las personas ni sus claves.\n'
                'Si se cambia la red, hágalo desde la consola del servidor: la conexión puede cortarse.', escribir='RESTAURAR', aceptar='Restaurar')):
            r = await a.aplicar('wv-restaurar', 'restaurar', x['id'])
            if r is not None:
                await a.push_screen_wait(Texto('Configuración restaurada', '\n'.join(r['salida'])))


# ------------------------------------------------------------------------------------------------ instalación
class Instalacion(Ajuste):
    clave, titulo = 'instalacion', 'Instalación del servidor'
    ayuda = ('Las etapas con las que se instaló y endureció el servidor. Aquí solo se consultan: si una etapa debe repetirse, se hace desde la consola '
             'del servidor con «sudo wv-install» (la guía de instalación explica cómo).')
    ACCIONES = ('instalacion-cerrar',)

    def cuerpo(self):
        yield bloque('inst-cuenta', fila('', ('Cerrar la cuenta de instalación', 'instalacion-cerrar', 'primary')))   # la acción principal, arriba
        yield Static(id='cuenta-inicial', classes='despues')
        yield DataTable(id='tabla-etapas', cursor_type='row', zebra_stripes=True)

    def resumen(self):
        i = self.app.instalacion
        if not i:
            return '-'
        pendientes = [e for e in i['etapas'] if e['estado'] != 'hecha']
        return 'Cuenta abierta' if i['cuenta_inicial'] else f'{len(pendientes)} etapa(s) por hacer' if pendientes else 'Completa'

    def pintar(self):
        i = self.app.instalacion
        if not i:
            return
        cuenta = i['cuenta_inicial']
        t = self.query_one('#tabla-etapas', DataTable)
        if not t.columns:
            t.add_columns('Etapa', 'Qué hace', 'Estado')
        t.clear()
        for e in i['etapas']:
            t.add_row(e['numero'], e['descripcion'], e['estado'], key=e['numero'])
        self.query_one('#cuenta-inicial', Static).update(
            f'[b]Cuenta de instalación «{escape(cuenta)}»: abierta.[/] Todavía entra por SSH y por el panel web: mientras siga abierta, el servidor no está '
            'terminado. Ciérrela cuando haya comprobado que su cuenta de administrador (adm-…) entra. Seguirá sirviendo en la consola, para emergencias. '
            'Si falla el cierre, la configuración anterior se restaura sola.'
            if cuenta else 'La cuenta de instalación está cerrada: solo entran las cuentas de administración.')
        self.query_one('#inst-cuenta').display = bool(cuenta)

    async def hacer(self, accion):
        a = self.app
        cuenta = a.instalacion.get('cuenta_inicial')
        if not cuenta:
            return a.notify('La cuenta de instalación ya está cerrada.')
        if not await a.push_screen_wait(Confirmar(
                'Cerrar la cuenta de instalación',
                f'«{cuenta}» dejará de entrar por SSH y por el panel web. Seguirá entrando en la consola del servidor, para emergencias.\n\n' +
                K.AVISO_WEBMIN + '\n\n'
                'Antes de seguir, compruebe en otra conexión que su cuenta de administrador (adm-…) entra al servidor y al panel web. '
                'Si algo falla al cerrar, la configuración anterior se restaura sola.', escribir='CERRAR', aceptar='Cerrar la cuenta')):
            return
        r = await a.aplicar('wv-install', '--cerrar-cuenta-inicial', json_=False)
        if r is not None:
            await a.push_screen_wait(Texto('Cuenta de instalación cerrada', '\n'.join(r['salida'][-4:])))


PANELES = [Internet, Correo, Horario, Certificado, Red, Plazos, Bloqueos, Aide, Restaurar, Instalacion]


# ------------------------------------------------------------------------------------------------ la pantalla
class Servidor(Maestro):
    def lista(self):
        yield Static('Elija un ajuste para verlo o cambiarlo.', classes='nota')
        yield OptionList(*[Option(nombre, id=k) for k, nombre in K.AJUSTES], id='lista-ajustes')

    def detalle(self):
        with ContentSwitcher(initial='s-internet', id='ajustes'):
            for cls in PANELES:
                yield cls(id='s-' + cls.clave)

    def panel(self, clave):
        return self.query_one('#s-' + clave, Ajuste)

    def pintar(self):
        lista = self.query_one('#lista-ajustes', OptionList)
        for cls_nombre in K.AJUSTES:
            clave, nombre = cls_nombre
            p = self.panel(clave)
            p.pintar()
            texto = p.resumen()
            bajo = texto.lower()
            estilo = ('yellow' if any(x in bajo for x in ('vencer', 'vencido', 'abierta', 'sin confirmar', 'activo(s)')) else
                      'green' if bajo.startswith('activo') else 'dim')
            estilo = {'yellow': self.app.tono('warning'), 'green': self.app.tono('success')}.get(estilo, 'dim')
            lista.replace_option_prompt(clave, Text.assemble((nombre.ljust(24), 'bold'), (texto, estilo), no_wrap=True, overflow='ellipsis'))

    def mostrar(self, clave, foco=True):
        self.query_one(ContentSwitcher).current = 's-' + clave
        self.query_one('#lista-ajustes', OptionList).highlighted = [k for k, _ in K.AJUSTES].index(clave)
        if foco:
            self.ver_detalle()
            self.call_after_refresh(self.enfocar_detalle)

    def resumen(self, clave):
        return self.panel(clave).resumen()

    def enfocar_lista(self):
        self.query_one('#lista-ajustes', OptionList).focus()

    def on_option_list_option_highlighted(self, e):
        if e.option_list.id == 'lista-ajustes' and self.ancho and e.option is not None:     # al lado de la lista, el panel sigue al cursor
            e.stop()
            self.query_one(ContentSwitcher).current = 's-' + e.option.id

    def on_option_list_option_selected(self, e):
        if e.option_list.id == 'lista-ajustes':
            e.stop()
            self.mostrar(e.option.id)

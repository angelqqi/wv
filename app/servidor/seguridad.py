"""Ajustes: plazos de vencimiento y bloqueos."""
from rich.markup import escape

import cache
import constantes as K
import datos as d
import ui
from .comun import elegir_fila


# ------------------------------------------------------------------ plazos
def plazos():
    p = d.plazos()
    c, k = p['claves'], p['cert']

    def cambiar():
        ui.pantalla('Plazos de vencimiento')
        campos = [('claves.max_days', 'Días que dura una clave', c['max_days']), ('claves.warn_days', 'Días de aviso antes de que venza una clave', c['warn_days']),
                  ('cert.warn_days', 'Días de aviso antes de que venza el certificado', k['warn_days']),
                  ('cert.validity_days', 'Días que durará el próximo certificado', k['validity_days'])]
        nuevos = []
        for nombre, rotulo, actual in campos:
            v = ui.pedir_texto(rotulo, actual, validar=lambda x: None if x.isdigit() else 'Solo números de días.')
            if v != str(actual):
                nuevos.append(f'{nombre}={v}')
        if not nuevos:
            return ui.avisar('No cambió ningún plazo.', 'yellow')
        ui.cambiar('', 'plazos', *nuevos)      # una sola llamada: la herramienta valida el conjunto y guarda todo o nada

    return (f'Las claves duran {c["max_days"]} días y se avisa {c["warn_days"]} días antes.\n'
            f'El certificado de la VPN se avisa {k["warn_days"]} días antes de vencer; el próximo que se cree dura {k["validity_days"]} días.',
            [('Cambiar plazos', cambiar)])


# ------------------------------------------------------------------ bloqueos
def filas_bloqueos(b):
    return ([(('ip', x['ip']), ('Dirección IP', x['ip'], f'intentos fallidos en {K.JAULAS.get(x["jaula"], x["jaula"])} (dura 1 hora)'))
             for x in b.get('ips', [])]
            + [(('cuenta', x['cuenta']), ('Cuenta de administración', x['cuenta'], f'claves erróneas; se libera en {x["minutos"]} min'))
               for x in b.get('cuentas', [])])


def bloqueos():
    filas = filas_bloqueos(d.bloqueos())

    def desbloquear():
        r = elegir_fila('¿Cuál se desbloquea?', filas, ('Qué', 'Quién', 'Motivo'))
        if not r:
            return
        tipo, objetivo = r
        texto = ('Quien use esa dirección podrá volver a intentar entrar. Si era un ataque, volverá a bloquearse al fallar.' if tipo == 'ip'
                 else 'La cuenta podrá entrar de inmediato con su clave actual. Si el usuario la olvidó, cree una clave nueva en su ficha.')
        if ui.confirmar('Levantar el bloqueo', f'{objetivo}\n\n{texto}', aceptar='Desbloquear'):
            ui.aplicar('wv-vpn', 'desbloquear', objetivo, aviso='Bloqueo levantado.')

    texto = escape('\n'.join(f'{q}  {quien}: {m}' for _, (q, quien, m) in filas)) or 'No hay direcciones ni cuentas bloqueadas.'
    return texto, [('Desbloquear', desbloquear), ('Actualizar', cache.limpiar)] if filas else [('Actualizar', cache.limpiar)]

"""Servidor: lista de ajustes con su estado a la vista. Cada ajuste vive en su módulo; docs en app/MAPA.md."""
import constantes as K
import datos as d
import ui
from .acceso import correo, horario, internet
from .certificado import certificado
from .comun import elegir_fila, panel
from .integridad import aide
from .red import red
from .seguridad import bloqueos, filas_bloqueos, plazos
from .sistema import cerrar_cuenta, instalacion, restaurar


# ------------------------------------------------------------------ la lista
def res_internet():
    i = d.internet()
    return f'Activo: {i.get("direccion")}' if i.get('acceso_internet') == 'si' else 'Apagado'


def res_cert():
    return {'vigente': 'Vigente', 'por_vencer': 'Por vencer', 'vencido': 'Vencido'}[d.certificado()['certificado']]


def res_horario():
    h = d.config_accesos().get('acceso', {})
    return f'{h.get("start")} a {h.get("end")}'


def res_instalacion():
    i = d.instalacion()
    pend = sum(e['estado'] != 'hecha' for e in i['etapas'])
    return 'Cuenta abierta' if i['cuenta_inicial'] else f'{pend} etapa(s) por hacer' if pend else 'Completa'


PANELES = {'internet': (internet, res_internet), 'correo': (correo, lambda: 'Activo' if d.config_accesos().get('correo', {}).get('enabled') else 'Apagado'),
           'horario': (horario, res_horario), 'certificado': (certificado, res_cert),
           'red': (red, lambda: (r := d.red()) and ('Cambio sin confirmar' if r.get('pending') else r.get('address', '-'))),
           'plazos': (plazos, lambda: f'Claves {d.plazos()["claves"]["max_days"]} días'),
           'bloqueos': (bloqueos, lambda: f'{n} activo(s)' if (n := len(filas_bloqueos(d.bloqueos()))) else 'Ninguno'),
           'aide': (aide, lambda: f'{sum(g["activo"] for g in a["grupos"])} de {len(a["grupos"])} grupos' if (a := d.aide()) else '-'),
           'restaurar': (restaurar, lambda: f'{len(d.puntos()["puntos"])} punto(s)'),
           'instalacion': (instalacion, res_instalacion)}
AYUDAS = {
    'internet': 'Apagado, la VPN solo se usa desde la oficina. Encendido, los usuarios con VPN también entran desde su casa o el celular. '
                'SSH, el panel web y las carpetas siguen cerrados a internet.\n\nAntes de activar: en el router, reenviar el puerto UDP 1194 a la IP del servidor.\n'
                'Con un nombre de dominio, el servidor avisa su IP al DNS cada 5 minutos (URL de actualización del servicio DNS).\nCon IP fija no hace falta URL.',
    'correo': 'Los avisos salen siempre cifrados, por una cuenta de correo que usted elige. Gmail sirve con una «contraseña de aplicación» '
              '(exige verificación en dos pasos).\nCon «Otro servidor (SMTP)» puede usar el de su empresa: puerto 587 (STARTTLS) o 465 (SSL/TLS).\n'
              'Outlook.com personal ya no acepta contraseña por SMTP: no sirve.',
    'horario': 'Los accesos fuera de este horario se avisan por correo y salen marcados en Vigilancia.',
    'certificado': 'Es la «cédula» con la que el servidor se identifica ante los celulares y computadores. Vence cada cierto tiempo.\n'
                   'Para renovarlo sin cortar a nadie se prepara uno nuevo, se entrega a cada usuario y recién entonces se cambia.',
    'red': 'Dirección fija del servidor en la oficina, router y DNS. Tras un cambio se puede entrar solo desde la red nueva.\n'
           'Es el ajuste más delicado: un dato mal puesto lo deja fuera de alcance.\n'
           'La herramienta rechaza lo peligroso, hay que escribir CAMBIAR RED y, si nadie confirma desde una conexión nueva, la red anterior vuelve sola.',
    'plazos': 'Cuánto dura una clave y cuánto antes se avisa que va a vencer (en Inicio y, si está encendido, por correo). Lo mismo para el certificado de la VPN.\n'
              'Los cambios valen desde ya para las cuentas existentes.',
    'bloqueos': 'Tras varios intentos fallidos el servidor bloquea la IP (1 hora) o la cuenta de administración (15 minutos).\n'
                'Levante un bloqueo solo si sabe que fue un error de una persona conocida. Los bloqueos se levantan solos al cumplirse el plazo.',
    'aide': 'Cada día se compara el servidor con una «foto». Aquí se elige qué archivos entran.\nTras cambiarlo hay que aprobar la foto nueva en Vigilancia.',
    'restaurar': 'Una copia de la configuración del servidor (red, cortafuegos, Samba, VPN, SSH, áreas...), no de los archivos de las personas.\n'
                 'Cree un punto antes de un cambio delicado; si algo sale mal, restáurelo. Antes de restaurar se guarda otro punto, así que también se puede deshacer. Las cuentas y claves no se tocan.',
    'instalacion': 'Las etapas con las que se instaló el servidor. Aquí solo se consultan: para repetir una, se hace desde la consola del servidor con «sudo wv-install» (la guía de instalación explica cómo).',
}


def abrir(clave):
    panel(dict(K.AJUSTES)[clave], AYUDAS[clave], PANELES[clave][0])


def servidor():
    while True:
        filas = []
        with ui.con.status(ui.LEYENDO):
            for clave, nombre in K.AJUSTES:
                try:
                    estado = PANELES[clave][1]()
                except d.Fallo:
                    estado = 'no disponible'
                filas.append((clave, (nombre, estado)))
        ui.pantalla('Servidor', datos=True)
        r = elegir_fila('Elija un ajuste', filas, ('Ajuste', 'Estado'), recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
        abrir(r)

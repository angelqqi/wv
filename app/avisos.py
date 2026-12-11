"""Ordena las líneas de `wv-vpn check`: avisos del servidor por un lado y cambios en archivos (AIDE) por otro."""
import re

_ARCHIVOS = re.compile(r'^(integrity|integridad): (cambios respecto de la base\. )?')
_COMPARADO = re.compile(r' \[comparado ([^\]]+)\]$')


def separar(problemas):
    """(servidor, archivos, comparado, consejo). Las líneas de archivos quedan sin el prefijo ni la fecha repetidos."""
    servidor, archivos, comparado, consejo = [], [], '', ''
    for linea in problemas:
        fecha = _COMPARADO.search(linea)
        if fecha:
            comparado, linea = fecha[1], linea[:fecha.start()]
        if not _ARCHIVOS.match(linea):
            servidor.append(linea)
        elif 'Para investigar' in linea:
            consejo = _ARCHIVOS.sub('', linea)
        else:
            archivos.append(_ARCHIVOS.sub('', linea))
    return servidor, archivos, comparado, consejo


def corto(aviso):
    """El aviso sin las instrucciones entre paréntesis, para el resumen de Inicio."""
    return aviso.split(' (')[0]

"""Paleta de comandos propia (Ctrl+P). Solo navega y abre cosas: NO incluye el comando «Screenshot» de Textual,
que guardaría en un archivo lo que haya en pantalla (claves y QR). Los nombres de usuario salen de la lista ya leída."""
from functools import partial

from textual.command import DiscoveryHit, Hit, Provider

import constantes as K


class Proveedor(Provider):
    def comandos(self):
        a = self.app
        for k, t in K.SECCIONES:
            yield f'Ir a {t}', 'Cambiar de sección', partial(a.action_ir, k)
        for k, t in K.AJUSTES:
            yield f'Servidor › {t}', 'Abrir el ajuste', partial(a.action_ir, 's-' + k)
        yield 'Nuevo usuario', 'Crear un usuario', a.action_nueva
        yield 'Buscar un usuario', 'Ir a la lista y escribir en el buscador', a.action_buscar
        yield 'Ayuda y teclas', 'Cómo se usa la app', a.action_ayuda
        for p in a.lista:
            yield f'Usuario: {p["usuario"]} ({p["rol"]})', 'Abrir su ficha', partial(a.abrir_ficha, p['usuario'])

    async def discover(self):
        for texto, ayuda, orden in self.comandos():
            if not texto.startswith('Usuario:'):     # sin escribir nada, solo lo general; los usuarios aparecen al buscar
                yield DiscoveryHit(texto, orden, help=ayuda)

    async def search(self, consulta):
        m = self.matcher(consulta)
        for texto, ayuda, orden in self.comandos():
            puntos = m.match(texto)
            if puntos > 0:
                yield Hit(puntos, m.highlight(texto), orden, help=ayuda)

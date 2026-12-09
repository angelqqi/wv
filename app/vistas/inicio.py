"""Inicio: el resumen y lo pendiente. Cada pendiente trae su porqué y su propio botón (antes los botones iban juntos abajo)."""
from rich.markup import escape
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Static

from .base import Aviso, Vista


class Inicio(Vista):
    def compose(self):
        with VerticalScroll():
            yield Static(id='resumen', classes='resumen')
            yield Static('Pendiente', classes='bloque')
            yield Vertical(id='pendientes')

    def lineas(self):
        """[(nivel, texto, *botones)]: lo que hay pendiente, en orden de importancia."""
        a = self.app
        out = []
        if a.cambios:
            out.append(('aviso', f'[b]Cambios en archivos importantes[/] ({len(a.cambios)}): {escape("; ".join(a.cambios))}',
                        ('Revisar', 'ir:vigilancia', 'primary')))
        for c in a.claves_vencen:
            cuando = f'venció hace {-c["dias"]} días' if c['dias'] < 0 else f'vence en {c["dias"]} días'
            out.append(('peligro' if c['dias'] < 0 else 'aviso', f'[b]Clave de {escape(c["usuario"])}[/] ({c["tipo"]}): {cuando}',
                        ('Ver ficha', f'ficha:{c["usuario"]}')))
        c = a.certificado
        if c:
            if c['certificado'] != 'vigente':
                dias = int(c['dias_restantes'])
                out.append(('peligro' if dias < 0 else 'aviso', '[b]Certificado de la VPN[/]: ' +
                            (f'venció hace {-dias} días' if dias < 0 else f'vence en {dias} días'), ('Abrir', 'ir:s-certificado')))
            if 'anterior_huella' in c:
                out.append(('aviso', '[b]Certificado de la VPN[/]: cambio hecho sin cerrar', ('Abrir', 'ir:s-certificado')))
        cuenta = a.instalacion.get('cuenta_inicial')
        if cuenta:
            out.append(('aviso', f'[b]Cuenta de instalación «{escape(cuenta)}»[/]: sigue entrando por SSH y por el panel web. '
                        'Compruebe que su cuenta de administrador entra y ciérrela.',
                        ('Cerrar la cuenta', 'instalacion-cerrar', 'primary'), ('Detalle', 'ir:s-instalacion')))
        nb = len(a.bloqueos.get('ips', [])) + len(a.bloqueos.get('cuentas', []))
        if nb:
            out.append(('aviso', f'[b]Bloqueos activos[/] ({nb}): direcciones o cuentas bloqueadas por intentos fallidos', ('Ver', 'ir:s-bloqueos')))
        if a.red.get('pending'):
            out.append(('peligro', '[b]Red del servidor[/]: cambio sin confirmar, se deshace solo', ('Confirmar', 'ir:s-red', 'primary')))
        return out

    def pintar(self):
        a = self.app
        activas = [p for p in a.lista if p['estado'] == 'activo']
        remotas = [p for p in activas if p['ip_vpn'] != '-']
        self.query_one('#resumen', Static).update(f'[b]{len(activas)}[/] usuarios activos · [b]{len(remotas)}[/] con acceso remoto')
        caja = self.query_one('#pendientes')
        if not caja.is_attached:     # la app se está cerrando: no queda pantalla que pintar
            return
        if not caja.is_mounted:      # los datos llegaron antes de que se terminara de armar la pantalla
            self.call_after_refresh(self.pintar)
            return
        caja.remove_children()
        lineas = self.lineas()
        caja.mount(*[Aviso(*x) for x in lineas] if lineas else [Aviso('bien', 'Nada pendiente.')])

    async def hacer(self, accion):
        await self.app.hacer(accion)   # las acciones de cada aviso las atiende la pantalla a la que pertenecen

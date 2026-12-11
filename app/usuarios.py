"""Usuarios: lista con búsqueda, alta, ficha y cuenta de administración."""
import os
import re
import tempfile

from rich.markup import escape

import constantes as K
import datos as d
import ui


def correo_ok(x):
    return None if not x or K.CORREO.fullmatch(x) else 'El correo no es válido.'


def nombre_ok(x):
    return None if x else 'Falta el nombre completo.'


def usuarios():
    """La lista es el menú: escribir filtra por usuario o área."""
    while True:
        ps = ui.leer(d.personas)
        cab, lineas = ui.columnas(
            [(p['usuario'], p['rol'], 'Sí' if p['ip_vpn'] != '-' else 'No', 'Activa' if p['estado'] == 'activo' else 'Sin acceso', p['clave_vence'])
             for p in ps], ('Usuario', 'Área', 'Remoto', 'Estado', 'Clave vence'))
        ui.pantalla('Usuarios', datos=True)
        r = ui.menu('Elija un usuario', [('+', '+ Nuevo usuario'), (None, cab), *[(p['usuario'], l) for p, l in zip(ps, lineas)]], buscar=True, recarga=True)
        if r is None:
            return
        if r is ui.RECARGAR:
            continue
        try:
            if r == '+':
                alta()
            else:
                ficha(r)
        except ui.Atras:
            pass


def alta():
    areas = ui.leer(d.roles)
    if not areas:
        return ui.avisar('No hay áreas ni roles definidos todavía.', 'yellow')
    usados = set(ui.leer(d.nombres_usados))     # el servidor guarda también los eliminados: sus nombres no se reutilizan

    def usuario_ok(x):
        if not K.USUARIO.fullmatch(x):
            return 'En minúsculas y números, de 3 a 20 caracteres, empieza con letra.'
        if x in usados:
            return f'«{x}» ya se usó (los nombres de usuarios eliminados no se reutilizan). Pruebe otro, p. ej. {x}2.'

    ui.pantalla('Nuevo usuario')
    u = ui.pedir_texto('Usuario', validar=usuario_ok)
    nombre = ui.pedir_texto('Nombre completo', validar=nombre_ok)
    correo = ui.pedir_texto('Correo (opcional)', validar=correo_ok)
    area = ui.menu('Área o rol', [(r, r if r in K.FIJOS else f'{r} (área)') for r in areas], volver=None)
    remoto = area in K.FIJOS or ui.si('¿Podrá entrar desde fuera (VPN)?')
    if not ui.confirmar('Crear el usuario', f'Usuario: {u}\nNombre: {nombre}\nCorreo: {correo or "-"}\nÁrea: {area}\nRemoto: {"sí" if remoto else "no"}',
                        aceptar='Crear'):
        return
    extra = ['--vpn', 'yes'] if remoto and areas[area]['vpn'] == 'con_opcion' else []
    if ui.cambiar(u, 'add', u, '--role', area, *extra, stdin=f'{nombre}\n{correo}\n'):
        ficha(u)


def ficha(u):
    while True:
        try:
            p = ui.leer(d.persona, u)
        except d.Fallo as e:
            return ui.avisar(str(e), 'bold red')
        roles = ui.leer(d.roles)
        activa, remoto, fijo = p['status'] == 'active', p.get('vpn') == 'yes', p['role'] in K.FIJOS
        admin = p.get('admin', 'no')
        puede_admin = activa and remoto and p['role'] == K.ROL_ADMIN
        quien = f'{p.get("name", u)} ({u})'
        ui.pantalla('Usuarios · ' + u, datos=True)
        ui.panel(f'Área:     {escape(p["role"])}\nCorreo:   {escape(p.get("email") or "-")}\n'
                 f'Estado:   {"activa" if activa else "sin acceso"}\n'
                 f'Remoto:   {"desde " + p["ip"] if remoto else "no"}{" (siempre, por su área)" if fijo else ""}'
                 + (f'\nAdmin:    {escape(admin) + " · clave vence " + escape(p.get("admin_password_expires", "-")) if admin != "no" else "sin cuenta"}'
                    if puede_admin else ''), titulo=escape(quien))
        if not activa:
            ui.con.print('Este usuario no puede entrar a la VPN ni a las carpetas.', style='yellow')
        if not activa:
            ops = [('habilitar', 'Devolver acceso'), ('eliminar', 'Eliminar usuario')]
        else:
            ops = [('clave-samba', 'Nueva clave de carpetas')]
            ops += [('clave-vpn', 'Nueva clave VPN'), ('otp', 'Nuevo QR'), ('perfil', 'Perfil VPN')] if remoto else [('remoto-dar', 'Dar acceso remoto')]
            ops += [('editar', 'Editar datos')] + ([('cambiar-area', 'Cambiar de área')] if len(roles) > 1 else [])
            if puede_admin:
                ops += [('admin-clave', 'Nueva clave de administración')] if admin != 'no' else [('admin-crear', 'Crear cuenta de administración')]
            ops += [(None, '── Zona delicada ──')]
            ops += [('remoto-quitar', 'Quitar acceso remoto')] if remoto and not fijo else []
            ops += [('rotar', 'Renovar perfil VPN')] if remoto else []
            ops += [('deshabilitar', 'Dar de baja'), ('eliminar', 'Eliminar usuario')]
            ops += [('admin-eliminar', 'Eliminar la cuenta de administración')] if puede_admin and admin != 'no' else []
        accion = ui.menu('¿Qué quiere hacer?', ops, recarga=True)
        if accion is None:
            return
        if accion is ui.RECARGAR:
            continue
        try:
            if hacer(accion, u, p, quien, roles) == 'eliminado':
                return
        except ui.Atras:
            pass


def hacer(accion, u, p, quien, roles):
    si_ = lambda texto, titulo='Confirmar': ui.confirmar(titulo, texto, persona=quien)
    if (accion == 'eliminar' or accion.startswith('admin-')) and ui.leer(d.persona.fresco, u) != p:
        return ui.avisar('Los datos de este usuario cambiaron: revise la ficha y repita.', 'yellow')
    if accion in ('clave-vpn', 'clave-samba', 'otp'):
        orden, texto = {'clave-vpn': ('passwd', 'Se crea una clave VPN nueva. La anterior deja de servir.'),
                        'clave-samba': ('smb-passwd', 'Se crea una clave nueva para las carpetas. La anterior deja de servir.'),
                        'otp': ('otp-reset', 'Se crea un código QR nuevo. El del teléfono actual deja de servir.')}[accion]
        if si_(texto):
            ui.cambiar(u, orden, u)
    elif accion == 'perfil':        # no cambia llaves ni claves: vuelve a armar el mismo perfil
        ui.cambiar(u, 'profile', u, quien=quien)
    elif accion == 'editar':
        ui.pantalla('Editar a ' + quien)
        nombre = ui.pedir_texto('Nombre completo', p.get('name', ''), validar=nombre_ok)
        actual = '' if p.get('email') in (None, '-') else p['email']
        correo = ui.pedir_texto('Correo (opcional)', actual, validar=correo_ok)
        if (nombre, correo) != (p.get('name'), actual):
            nuevo = '-' if actual and not correo else correo      # «-» quita el correo; vacío lo mantiene
            ui.cambiar(u, 'edit', u, stdin=f'{nombre}\n{nuevo}\n')
    elif accion == 'cambiar-area':
        ui.pantalla('Cambiar de área a ' + quien)
        nuevo = ui.menu('Área nueva (cambia las carpetas a las que tiene acceso)', [(r, r) for r in roles if r != p['role']])
        if nuevo and si_(f'Pasa de {p["role"]} a {nuevo}.'):
            extra = ['--vpn', 'yes'] if p.get('vpn') == 'yes' and roles[nuevo]['vpn'] == 'con_opcion' else []
            ui.cambiar(u, 'setrole', u, nuevo, *extra, quien=quien)
    elif accion in ('deshabilitar', 'habilitar'):
        if si_('Se da de baja: no podrá entrar a la VPN ni a las carpetas. Sus archivos se conservan y se puede revertir con «Devolver acceso».'
               if accion == 'deshabilitar' else 'Vuelve a poder entrar a la VPN y a las carpetas.'):
            ui.cambiar(u, 'disable' if accion == 'deshabilitar' else 'enable', u, quien=quien)
    elif accion == 'rotar':
        if si_('Se revoca el perfil VPN actual y se crea uno nuevo.'):
            ui.cambiar(u, 'key-rotate', u, quien=quien)
    elif accion == 'eliminar':
        if ui.confirmar('Eliminar al usuario', 'Se borra su cuenta y su acceso. Sus archivos pasan a la carpeta de archivo.',
                        escribir=u, aceptar='Eliminar', persona=quien):
            if ui.cambiar(u, 'del', u, quien=quien):
                return 'eliminado'
    elif accion in ('remoto-dar', 'remoto-quitar'):
        dar = accion == 'remoto-dar'
        if si_('Podrá entrar a los archivos desde fuera de la oficina. Se le entregan clave y QR.' if dar
               else 'Dejará de poder entrar desde fuera. Sus archivos en la oficina no cambian.'):
            ui.cambiar(u, 'vpn-add' if dar else 'vpn-del', u)
    else:
        administracion(accion, u, quien)


def administracion(accion, u, quien):
    adm = 'adm-' + u
    if accion == 'admin-crear':
        ui.pantalla('Cuenta de administración de ' + quien)
        llave = ui.pedir_texto(
            'Llave pública SSH', ayuda=f'Pegue la línea del archivo .pub (la crea el usuario con ssh-keygen -t ed25519).\n'
                                       f'Se crea {adm}: sudo, entrada por SSH con esa llave y usuario del panel web. Se entrega una clave que se muestra una sola vez.',
            validar=lambda x: None if re.fullmatch(r'(ssh-ed25519|sk-ssh-ed25519@openssh\.com) \S+( .*)?', x)
            else 'Pegue la línea completa (empieza con ssh-ed25519).')
        if not ui.confirmar('Crear la cuenta de administración', f'Se crea {adm}.\n\n{K.AVISO_WEBMIN}', persona=quien, aceptar='Crear la cuenta'):
            return
        with tempfile.NamedTemporaryFile('w', suffix='.pub', delete=False) as f:    # la herramienta lee la llave de un archivo 0600
            f.write(llave + '\n')
        try:
            ui.cambiar(u, 'admin-add', u, '--pubkey', f.name, quien=quien)
        finally:
            os.unlink(f.name)
    elif accion == 'admin-clave':
        if ui.confirmar('Confirmar', f'Se crea una clave de administración nueva para {adm}. La anterior deja de servir.', persona=quien):
            ui.cambiar(u, 'admin-passwd', u, quien=quien)
    elif accion == 'admin-eliminar':
        if ui.confirmar('Eliminar la cuenta de administración',
                        f'Se borran {adm}, su carpeta, su llave SSH y su usuario del panel web. La cuenta diaria de {u} no cambia.\n\n{K.AVISO_WEBMIN}',
                        escribir=adm, aceptar='Eliminar la cuenta', persona=quien):
            ui.cambiar(u, 'admin-del', u, quien=quien, forzar=(
                'Última cuenta de administración', 'Si sigue, el servidor se queda sin administradores: solo servirá la consola del servidor.', adm))

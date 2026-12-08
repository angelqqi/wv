#!/usr/bin/env python3
"""Prueba un inicio de sesion real contra PAM. Uso: pamtest.py SERVICIO USUARIO  (clave por stdin)."""
import ctypes
import ctypes.util
import sys


class Message(ctypes.Structure):
    _fields_ = [('style', ctypes.c_int), ('text', ctypes.c_char_p)]


class Response(ctypes.Structure):
    _fields_ = [('resp', ctypes.c_void_p), ('code', ctypes.c_int)]


CONV = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(Message)),
                        ctypes.POINTER(ctypes.POINTER(Response)), ctypes.c_void_p)


class Conv(ctypes.Structure):
    _fields_ = [('conv', CONV), ('data', ctypes.c_void_p)]


def main():
    service, user = sys.argv[1], sys.argv[2]
    password = sys.stdin.readline().rstrip('\n').encode()
    pam = ctypes.CDLL(ctypes.util.find_library('pam') or 'libpam.so.0')
    libc = ctypes.CDLL(None)
    libc.calloc.restype = ctypes.c_void_p
    libc.strdup.restype = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]

    def conv(n, messages, responses, _):
        buf = libc.calloc(n, ctypes.sizeof(Response))
        arr = ctypes.cast(buf, ctypes.POINTER(Response))
        for i in range(n):
            if messages[i].contents.style == 1:      # PAM_PROMPT_ECHO_OFF: pide la clave
                arr[i].resp = libc.strdup(password)
        responses[0] = arr
        return 0

    handle = ctypes.c_void_p()
    c = Conv(CONV(conv), None)
    rc = pam.pam_start(service.encode(), user.encode(), ctypes.byref(c), ctypes.byref(handle))
    if rc == 0:
        rc = pam.pam_authenticate(handle, 0)
    if rc == 0:
        rc = pam.pam_acct_mgmt(handle, 0)
    pam.pam_end(handle, rc)
    sys.exit(0 if rc == 0 else 1)


if __name__ == '__main__':
    main()

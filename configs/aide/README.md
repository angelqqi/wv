# AIDE (bloque 6)
- `aide.json` -> /etc/wv-vpn/ (640). Editable; luego `wv-aide apply`.
- La instalación la hace `wv-install` (etapas 15 y 16): instala aide y wv-aide y aplica.
- Reglas de auditd para las mismas rutas: ../audit/60-wv.rules (+ 62-wv-ssh-keys.rules generado por wv-aide).
- Guia de uso: docs/GUIA-AIDE.md.

# Watchtower Vault (wv) — versión 1.0.0

Endurece y administra un servidor de archivos **Samba** sobre **Ubuntu Server 26.04**, para una pyme: carpetas por área, acceso remoto solo por **OpenVPN con OTP**, SSH con llave, cortafuegos, auditoría, control de integridad (AIDE) y una **app de terminal** para administrar sin saber comandos. Proyecto de especialidad (Ciberseguridad, AIEP) basado en el CIS Benchmark.

## Qué hay aquí

| Carpeta | Contenido |
|---|---|
| `install/` | El instalador por etapas (`install.sh`) |
| `configs/` | Archivos de configuración que el instalador deja en el servidor |
| `scripts/` | Las herramientas `wv-*` (VPN, red, restaurar, acceso, integridad…) |
| `app/` | La app de administración (`wv-app`, en la terminal) |
| `docs/` | Guías de uso, en español |

## Instalar

Requisitos: Ubuntu Server 26.04 recién instalado con OpenSSH, internet, una IP fija libre y la IP del PC de administración. En el servidor:

```bash
git clone https://github.com/angelqqi/wv.git
cd wv
chmod +x install/install.sh
sudo bash install/install.sh
```

Siga la [guía de instalación y configuración](docs/GUIA-INSTALACION.md) hasta el final: incluye crear el primer administrador y cerrar la cuenta inicial.

## Después de instalar

1. [Usar la app](docs/GUIA-APP.md) (`sudo wv-app`): usuarios, áreas, avisos y ajustes.
2. Guías de apoyo: [áreas y carpetas](docs/GUIA-AREAS-Y-CARPETAS.md), [puntos de restauración](docs/GUIA-RESTAURAR.md), [espacio en disco](docs/GUIA-ESPACIO.md), [integridad con AIDE](docs/GUIA-AIDE.md), [acceso desde internet](docs/GUIA-ACCESO-INTERNET.md), [renovar el certificado de la VPN](docs/GUIA-RENOVAR-CERTIFICADO-VPN.md) y el [glosario](docs/GLOSARIO-Watchtower-Vault.md).

## Licencia

Software libre bajo la **GNU General Public License v3.0 o posterior** (GPL-3.0-or-later): puede usarlo, estudiarlo, modificarlo y compartirlo; quien distribuya una versión modificada debe hacerlo con esta misma licencia y entregar su código. El texto completo está en [LICENSE](LICENSE). Copyright (C) 2026 Proyecto Watchtower Vault.

Este proyecto se basa en el CIS Benchmark para Ubuntu Linux, que es propiedad de CIS y no se incluye aquí: descárguelo desde [cisecurity.org](https://www.cisecurity.org/cis-benchmarks). Samba, OpenVPN, AIDE, Fail2ban, Webmin y las demás herramientas que el instalador configura son software de terceros, con sus propias licencias.

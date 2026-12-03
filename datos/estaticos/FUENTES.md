# Fuentes de `datos/estaticos/`

Cada archivo de esta carpeta se versiona sin editar (salvo los catálogos que escribe el equipo) y queda fijado por su sha256. El `detector_version` de cada señal incluye un hash de estos archivos, así que cambiar uno cambia la versión.

| Archivo | Origen | Versión | Descargado | Licencia | sha256 |
|---|---|---|---|---|---|
| `psl.dat` | https://publicsuffix.org/list/public_suffix_list.dat | `2026-11-15_20-20-54_UTC` (commit `bfd12e0`) | 2026-11-16 | MPL-2.0 | `1a34848b0d06cdcf918cb3db817bea3db707b67063c926997c9366df1f925ae2` |
| `confusables.txt` | https://www.unicode.org/Public/18.0.0/security/confusables.txt | Unicode 18.0.0 (2026-08-06) | 2026-12-02 | Unicode License v3 (https://www.unicode.org/terms_of_use.html) | `6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92` |
| `plataformas.txt` | Nowak, Mazurczyk y Syta (2026), *Phishing in the noise*, Cryptology ePrint 2026/1501, apéndice B (p. 12) | 126 dominios ápice | 2026-12-02 (transcrito) | CC BY (preprint) | `4129f405b37fd1e20deb98bdb58183b6c46a9fafe687eea3bbefa6c4f164b51f` |

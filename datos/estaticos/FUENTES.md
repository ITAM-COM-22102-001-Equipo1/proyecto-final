# Fuentes de `datos/estaticos/`

Cada archivo de esta carpeta se versiona sin editar (salvo los catálogos que escribe el equipo) y queda fijado por su sha256. El `detector_version` de cada señal incluye un hash de estos archivos, así que cambiar uno cambia la versión.

| Archivo | Origen | Versión | Descargado | Licencia | sha256 |
|---|---|---|---|---|---|
| `psl.dat` | https://publicsuffix.org/list/public_suffix_list.dat | `2026-11-15_20-20-54_UTC` (commit `bfd12e0`) | 2026-11-16 | MPL-2.0 | `1a34848b0d06cdcf918cb3db817bea3db707b67063c926997c9366df1f925ae2` |
| `confusables.txt` | https://www.unicode.org/Public/18.0.0/security/confusables.txt | Unicode 18.0.0 (2026-08-06) | 2026-12-02 | Unicode License v3 (https://www.unicode.org/terms_of_use.html) | `6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92` |
| `plataformas.txt` | Nowak, Mazurczyk y Syta (2026), *Phishing in the noise*, Cryptology ePrint 2026/1501, apéndice B (p. 12) | 126 dominios ápice | 2026-12-02 (transcrito) | CC BY (preprint) | `4129f405b37fd1e20deb98bdb58183b6c46a9fafe687eea3bbefa6c4f164b51f` |

## Listas del catálogo con fuente externa

| Lista | Origen | Edición | Leído | Licencia | Criterio |
|---|---|---|---|---|---|
| `tlds_abusados` en `marcas.yaml` | Interisle Consulting Group, Cybercrime Information Center, «Phishing Activity in Top-level Domains», https://www.cybercrimeinfocenter.org/phishing-activity-in-tlds-may-april-2026 | 1-may-2025 a 30-abr-2026 | 2026-12-07 | © Interisle, todos los derechos reservados: se citan las cadenas de los TLD, no se republica la tabla | Los 20 TLD de mayor «TLD Phishing Score» (dominios de phishing por cada 10,000 delegados; Interisle solo clasifica TLD con ≥ 30,000 dominios y ≥ 25 de phishing). Por tasa, no por conteo: por conteo el primero es .com, con 53.7 por 10,000 |
| Sitios oficiales del extranjero en `marcas.yaml` (bbva, santander, hsbc, scotiabank, mercado-pago) | Dominios corporativos de los mismos grupos en otros países | — | 2026-12-07 | — | Cada uno resolvió por DNS el 7-dic (solo nombres del catálogo, nunca del stream) |

## Listas de validación (privadas, solo en la VM)

`deteccion/feeds.py` las baja dos veces al día a `datos/privado/feeds/` (fuera de git). Se cruzan en la VM con las señales; ningún dominio detectado se envía a terceros y las listas no se republican: el reporte lleva solo agregados.

| Lista | Origen | Términos | Nota |
|---|---|---|---|
| OpenPhish, feed comunitario | https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt (enlace de https://openphish.com/phishing_feeds.html) | Gratis; se acepta su Terms of Use; cada 12 h, volumen limitado | Se cita con la dirección del sitio y la fecha de acceso |
| SANS ISC, dominios recién vistos | https://isc.sans.edu/feeds/domaindata.json.gz (https://isc.sans.edu/diary/32452) | Gratis, con atribución y sin reventa; el autor pide no usarla como lista de bloqueo | Una de sus fuentes son los mismos logs de CT |
| PhishTank | — | Su User-Agent debe llevar un usuario registrado | Fuera hasta tener cuenta |

**Negativos: Tranco** (sitios populares, probablemente legítimos). Lista `382KL`, creada el 9-dic-2026 con datos del 10-nov al 9-dic (CrUX, Farsight, Majestic, Radar y Umbrella; combinación Dowdall, dominios registrables). Se bajó el top 100,000 de https://tranco-list.eu/download/382KL/100000 a `datos/descargas/tranco-382KL-100000.csv` en la VM (fuera de git), sha256 `3b0c9b5a0ca00cf72cd43dd6bf4ad8d81da1374d4ec40e5ad3d9832a788279b1`. Página de la lista: https://tranco-list.eu/list/382KL. Se cita como Le Pochat et al., «Tranco: A Research-Oriented Top Sites Ranking Hardened Against Manipulation», NDSS 2019, con el ID de la lista. Los nombres que dan señal van solo a `datos/privado/`.

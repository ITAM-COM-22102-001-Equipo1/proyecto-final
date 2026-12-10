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

## Exclusiones del WCC (Plan 3, Tarea 3)

| Archivo | Origen | Criterio | Estado |
|---|---|---|---|
| `exclusiones_wcc.txt` | Documentación pública de cada CDN; la URL va junto a cada sufijo | Sufijos de certificados que la CDN comparte entre clientes y que no están ya en la sección privada de la PSL ni en `plataformas.txt`. Un certificado con un SAN bajo uno de ellos no une dominios en el WCC (spec §5.4). Lo lee solo `procesamiento/campanas.py`: no entra en la huella de `detector_version` | `# propuesta (D32)`: sembrado por Claude sin abrir las fuentes; André confirma cada fuente y aprueba o corrige |

## Listas de validación (privadas, solo en la VM)

`deteccion/feeds.py` las baja dos veces al día a `datos/privado/feeds/` (fuera de git). Se cruzan en la VM con las señales; ningún dominio detectado se envía a terceros y las listas no se republican: el reporte lleva solo agregados.

| Lista | Origen | Términos | Nota |
|---|---|---|---|
| OpenPhish, feed comunitario | https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt (enlace de https://openphish.com/phishing_feeds.html) | Gratis; se acepta su Terms of Use; cada 12 h, volumen limitado | Se cita con la dirección del sitio y la fecha de acceso |
| SANS ISC, dominios recién vistos | https://isc.sans.edu/feeds/domaindata.json.gz (https://isc.sans.edu/diary/32452) | Gratis, con atribución y sin reventa; el autor pide no usarla como lista de bloqueo | Una de sus fuentes son los mismos logs de CT |
| PhishTank | — | Su User-Agent debe llevar un usuario registrado | Fuera hasta tener cuenta |

**Negativos: Tranco** (sitios populares, probablemente legítimos). Lista `382KL`, creada el 9-dic-2026 con datos del 10-nov al 9-dic (CrUX, Farsight, Majestic, Radar y Umbrella; combinación Dowdall, dominios registrables). Se bajó el top 100,000 de https://tranco-list.eu/download/382KL/100000 a `datos/descargas/tranco-382KL-100000.csv` en la VM (fuera de git), sha256 `3b0c9b5a0ca00cf72cd43dd6bf4ad8d81da1374d4ec40e5ad3d9832a788279b1`. Página de la lista: https://tranco-list.eu/list/382KL. Se cita como Le Pochat et al., «Tranco: A Research-Oriented Top Sites Ranking Hardened Against Manipulation», NDSS 2019, con el ID de la lista. Los nombres que dan señal van solo a `datos/privado/`.

## Fuentes del análisis (Plan 3, Tarea 2)

`procesamiento/descargas.py` las baja a `datos/privado/descargas/` (fuera de git), con el User-Agent del proyecto y sin reintentos. El manifiesto `datos/estaticos/descargas.json` sí se versiona: el manifiesto fija el sha256 de cada corrida. Los crudos de la 69-B y de los contratos viven solo en la VM.

| Fuente | URL | Página oficial | Descargado | Licencia |
|---|---|---|---|---|
| 69-B del SAT (`69b`) | https://wu1agsprosta001.blob.core.windows.net/agsc-publicaciones/Datos_abiertos/Documents_AGAFF/Listado_completo_69-B.csv | https://www.sat.gob.mx/minisitio/DatosAbiertos/contribuyentes_publicados.html | 2026-12-10 (VM); corte al 31-oct-2026 | Datos abiertos del SAT |
| Contratos 2023-2026 (`contratos_2023` a `contratos_2026`) | https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/lck/expedientes/obtener/ + `Contratos_CompraNet_2023.csv`, `Contratos_CompraNet_2024.csv`, `Contratos_ComprasMX_2025.csv`, `Contratos_ComprasMX_2026.csv` | https://comprasmx.buengobierno.gob.mx/datos-abiertos | 2026-12-10 (VM) | Información pública de libre uso con cita de la fuente (LGTAIP, DOF 20-03-2025, art. 3, fr. VIII, inciso j). La CC BY 4.0 de datos.gob.mx cubre solo el histórico 2010-2022, que este plan no usa |
| INEGI, Censo de Población y Vivienda 2020 (`censo2020`) | https://www.inegi.org.mx/contenidos/programas/ccpv/2020/tabulados/cpv2020_b_eum_01_poblacion.xlsx | https://www.inegi.org.mx/programas/ccpv/2020/ | 2026-12-10 (Mac), sha256 `387965e04fa3aa0494fdd35a6e6fd16f2da02f35a87289955f2f9df8a6c5f39d` (fijo en `FUENTES`) | Términos de libre uso de la información del INEGI; cita: «Fuente: INEGI, Censo de Población y Vivienda 2020» |
| Directorio de gob.mx (`directorio_gobmx`) | https://www.gob.mx/gobierno/js/chunk-59fc6dff.58d4e2bb.js | https://www.gob.mx/gobierno/ | 2026-12-10 (VM) | — (no se republica: solo se extraen enlaces, como en `oficiales_gobierno.txt`) |

## Mapa de dependencias (Tarea 5)

`dependencias_gobmx.csv` asigna a cada dominio registrado bajo gob.mx una dependencia (`dominio,clave,siglas,nombre,orden,cve_ent,certificados,fuente,estado_revision`). Cruza tres fuentes: los dominios de la tabla `gob_mx` de Cassandra con su número de certificados distintos; `clave_institucion`, `siglas` e `institucion` de los contratos de TI limpios (Tarea 4; nunca RFC ni proveedor); y los nombres del directorio de gob.mx (`directorio_gobmx`, verificado contra `descargas.json`). Los estatales salen de `estados.yaml`: `fuente = estados.yaml` si el dominio es un portal oficial de la lista, y `fuente = token` si solo coincide `<token>.gob.mx` (una adivinanza que hay que confirmar). La columna `fuente` dice qué fuente propuso cada fila. La llave del mapa es el dominio: una institución con varios dominios lleva la misma clave en cada uno (siglas, nombre, orden y `cve_ent` iguales en las filas revisadas). La clave de un estatal es `EST-<cve_ent>-<siglas>`. Una clave que compra en los contratos es APF: el mapa revisado no puede darle otro orden. Solo lleva dominios oficiales de gobierno y nombres de instituciones. Todas las filas son **propuestas** hasta que André las revisa (D31): las marca `revisado`, de mayor a menor número de certificados, hasta cubrir el 80 %; el resto queda `propuesta` y cae en «Sin dependencia asignada». Se regenera en la VM con `uv run --env-file .env python -m procesamiento.semilla_dependencias --limpios datos/privado/limpios --salida datos/estaticos/dependencias_gobmx.csv` (sobrescribe la revisión: regenerar solo antes de D31).

`poblacion_censo2020.csv` es la transcripción de la hoja `01` de ese xlsx: la fila «Población», columna «Total», de las 32 entidades, con los nombres del INEGI. La suma da 126,014,024, igual que la fila nacional. Las rutas de los contratos se confirmaron por GET directo; la página oficial la confirma André (Tarea 2, Step 4b). Conteos y codificación de cada descarga: `docs/investigacion/2026-12-10-fuentes-etapa-4.md`.

# Fuentes de la etapa 4: medición del 10-dic-2026

Evidencia de la Tarea 2 del Plan 3. Las descargas se hicieron en la VM el 10-dic-2026 a las 05:26 UTC con `uv run python -m procesamiento.descargas --todas` (User-Agent `huella-digital-bdnr/0.1 (proyecto academico ITAM)`, una descarga a la vez, sin reintentos). El censo también se bajó en la Mac. Los archivos viven solo en `datos/privado/descargas/` de la VM. El hash de cada descarga está en `datos/estaticos/descargas.json`. Aquí solo van conteos: ningún RFC ni nombre.

## Resumen

| Fuente | Bytes | sha256 (inicio) | Codificación | Columnas | Filas de datos |
|---|---|---|---|---|---|
| 69-B del SAT | 4,903,313 | `475c9962…` | cp1252, estricta | 20 | 15,126 |
| Contratos 2023 (CompraNet) | 185,812,881 | `770b6b78…` | cp1252 con 26 bytes fuera de la tabla | 73 (2 nombres repetidos) | 169,831 |
| Contratos 2024 (CompraNet) | 170,534,313 | `b26c69f0…` | cp1252 con 6 bytes fuera de la tabla | 73 (2 nombres repetidos) | 146,522 |
| Contratos 2025 (ComprasMX) | 157,994,543 | `fb0a0116…` | cp1252 con 10 bytes fuera de la tabla | 73 (2 nombres repetidos) | 129,236 |
| Contratos 2026 (ComprasMX) | 115,902,642 | `f34dbebd…` | cp1252 con 13 bytes fuera de la tabla | 73 (2 nombres repetidos) | 96,426 |
| INEGI, Censo 2020 (xlsx) | 495,180 | `387965e0…` | — | — | 32 entidades transcritas |
| Directorio de gob.mx (JS) | 51,192 | `5d2faacb…` | — | — | — |

Las filas se contaron con el lector `csv` de Python, que respeta los saltos de línea dentro de comillas. En la 69-B se saltan antes las 2 líneas de preámbulo.

## 69-B

- El preámbulo dice «Información actualizada al 31 de octubre de 2026».
- Situaciones: Definitivo 12,290; Sentencia Favorable 1,667; Presunto 829; Desvirtuado 340. Suman 15,126. Son los mismos conteos que esperaba el plan para ese corte.
- La descarga verificó el MD5 del cuerpo contra la cabecera `Content-MD5` del servidor.

## Contratos

- Los cuatro archivos traen el encabezado de 73 columnas, con 2 nombres de columna repetidos. La limpieza (Tarea 4) los renombra.
- **Codificación.** Son cp1252, pero cada archivo trae entre 6 y 26 bytes que cp1252 no define (por ejemplo `0x81` y `0x8d`). Con `errors="replace"` se convierten en `U+FFFD`. La Tarea 4 debe leerlos así y contar los reemplazos, en lugar de fallar.
- El servidor no da ETag y el HEAD responde 403, así que no hay hash fijo: el manifiesto guarda el de cada descarga.

## INEGI y directorio de gob.mx

- El xlsx del censo coincide con el `sha256_fijo` de `procesamiento/descargas.py`. La tabla `datos/estaticos/poblacion_censo2020.csv` suma 126,014,024, igual que la fila nacional.
- El directorio de gob.mx es el mismo archivo JS que lee `deteccion/extraer_oficiales.py`. Solo sirve para proponer el mapa de dependencias (Tarea 5).

## Pendiente

- André confirma en su navegador que las páginas oficiales de ComprasMX y del SAT ofrecen estos mismos enlaces (Tarea 2, Step 4b).

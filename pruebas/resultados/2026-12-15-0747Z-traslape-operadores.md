# Cuántos certificados distintos hay por autoridad (denominador de la consulta 3)

15 de diciembre de 2026. Lectura en la VM con el rol `analista`: solo `SELECT`, y solo conteos por autoridad (CA).

## Qué se encontró

La tasa de la consulta 3 salía demasiado alta para Let's Encrypt: 147.93 certificados con señal por millón. El numerador
cuenta todos los certificados con señal, pero el denominador contaba solo precertificados. Let's Encrypt manda casi todo
como certificado final, así que quedaba fuera la mayor parte de lo suyo. Con el denominador corregido, su tasa en la
misma ventana es de 27.74.

## Los conteos

`conteos_bucket`, cuatro logs, del 10 al 14 de diciembre. El mismo certificado puede estar en los dos operadores, y como
precertificado y como final, así que las columnas no se suman.

| CA | Precert, Elephant | Precert, ParcelYard | Final, Elephant | Final, ParcelYard |
|---|---|---|---|---|
| Let's Encrypt | 8,889,599 | 0 | 41,900,801 | 47,407,525 |
| Google Trust Services | 7,316,218 | 24,241,380 | 9,278,172 | 9,752,461 |
| Amazon | 4,879,245 | 1,177,579 | 468,262 | 168 |
| GoDaddy | 2,512,093 | 1,713,180 | 3,921,353 | 4,754,402 |
| DigiCert | 1,485,329 | 934,914 | 1,200,310 | 1,456,911 |
| Microsoft | 1,199,351 | 1,150,191 | 148,693 | 193,565 |
| SSL | 907,671 | 816,374 | 119,789 | 304,393 |
| ZeroSSL | 596,910 | 534,670 | 858,925 | 1,051,940 |
| Sectigo | 423,808 | 419,068 | 239,772 | 376,566 |

## Qué denominador se acerca más

Se leyeron las 4,819,871 entradas de los dos logs 2027h1 entre las 02:43 y las 06:43 UTC. De ellas se tomó 1 de cada 16
certificados, según su huella, y se contaron los distintos. La tabla dice cuántos distintos hay por cada uno que cuenta
el denominador: 1 es exacto, y más de 1 quiere decir que la tasa sale alta.

| CA | Distintos en la muestra | Antes: el precert mayor | Ahora: el conteo mayor |
|---|---|---|---|
| Let's Encrypt | 86,887 | 5.83 | 0.98 |
| Google Trust Services | 54,293 | 1.22 | 1.22 |
| Amazon | 4,879 | 1.08 | 1.08 |
| ZeroSSL | 2,828 | 2.01 | 1.29 |
| Microsoft | 2,271 | 1.07 | 1.07 |
| SSL | 1,305 | 1.23 | 1.23 |
| GoDaddy | 1,142 | 54.38 | 0.78 |
| Sectigo | 888 | 1.65 | 1.34 |
| DigiCert | 761 | 1.39 | 1.39 |

## Efecto en la ventana del ensayo

| CA | Certificados con señal | Tasa antes | Tasa ahora |
|---|---|---|---|
| Sectigo | 16 | 37.75 | 37.75 |
| Let's Encrypt | 1,315 | 147.93 | 27.74 |
| DigiCert | 36 | 24.24 | 24.24 |
| SSL | 18 | 19.83 | 19.83 |
| Google Trust Services | 413 | 17.04 | 17.04 |
| ZeroSSL | 15 | 25.13 | 14.26 |
| Microsoft | 13 | 10.84 | 10.84 |
| GoDaddy | 34 | 13.53 | 7.15 |
| Amazon | 12 | 2.46 | 2.46 |

Estas tasas son un cálculo a mano con los conteos de arriba. Las que se publican salen de la corrida final.

## Lectura

- Let's Encrypt tiene el conteo más alto porque emite mucho más que las otras. Su tasa queda cerca de la de Sectigo y
  DigiCert.
- **El orden entre tasas parecidas no es firme.** El denominador se desvía de 0.78 a 1.39 según la CA, y siete de las nueve
  tienen menos de 40 certificados con señal.

## Límites

- Es una muestra de cuatro horas, de madrugada y solo de los logs 2027h1.
- Un certificado cuyo precert llegó antes de la ventana y su final dentro de ella cuenta una vez, como debe ser; si la
  otra mitad cayó fuera, la razón de esa CA puede moverse. GoDaddy es el caso más sensible.
- El programa que hizo la muestra no está en el repo. La regla del denominador está en `combinar_q3`
  (`analisis/consultas.py`), con sus pruebas.

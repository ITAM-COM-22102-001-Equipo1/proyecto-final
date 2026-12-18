# Trazabilidad de un certificado, del log de CT al JSON público

Sin los datos del caso: con una huella, un número de serie o un índice, la búsqueda pública de CT devuelve el nombre del dominio. La cadena completa no se versiona.

| paso | tabla | encontrado |
|---|---|---|
| 1 | log de CT | sí |
| 2 | entradas | sí |
| 3 | por_dominio | sí |
| 4 | senales | sí |
| 5 | Neo4j | sí |
| 6 | JSON público | sí |

| marca | día (UTC) | bloque del JSON |
|---|---|---|
| programas-sociales | 2026-12-17 | marcas_por_dia |

- log de CT: «sí» = la entrada se volvió a leer del log oficial y su huella coincide con la de entradas (si entradas dice «no», se releyó sin comparar).
- entradas y por_dominio guardan 24 horas: después, «no» es lo normal (la fila caducó).
- El día es el inicio de vigencia del certificado, no el día en que se vio.

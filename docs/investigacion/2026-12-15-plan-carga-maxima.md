# Plan de la prueba de carga máxima (etapa 3)

Escrito el 15-dic-2026. Es la prueba 1 del [spec, sección 5.6](../superpowers/specs/2026-11-15-huella-digital-design.md#56-pruebas-de-carga-y-recuperación-etapa-3).

**Estado: el script está escrito y probado solo con piezas falsas. Todavía no se ha corrido contra ninguna base de datos, así que no hay ningún resultado que citar.**

## 1. Qué hace

Responde una pregunta: ¿cuántas entradas por segundo escribe un consumidor cuando no tiene que esperar a que lleguen?

En un día normal los consumidores casi siempre esperan. El 9-dic estuvieron poniéndose al día con su log el 25.3 % y el 31 % del tiempo ([compuerta del 9-dic](../../pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md)). Lo que se ha medido es lo que llega, no lo que el consumidor aguanta.

La prueba arranca un consumidor extra 3,000,000 de entradas atrás de la punta de Elephant. El consumidor lee, interpreta y escribe sin pausa hasta alcanzarla. Los 4 consumidores reales siguen trabajando al mismo tiempo.

Los pasos, en orden:

| Fase | Qué pasa | Cuánto dura |
|---|---|---|
| Antes | Se observa a producción sola. Si ya va atrasada, la prueba no crea nada y sale | 5 min |
| Carga | Se crean el keyspace `carga`, sus tablas y un rol. El consumidor de prueba trabaja sin pausa | hasta alcanzar al log, con tope de 120 min |
| Después | Se espera a que los consumidores reales vuelvan a lo normal | de 5 a 10 min |
| Verificación | Se cuenta, índice por índice, que todo lo confirmado esté en `carga.entradas` | alrededor de 1 min |
| Limpieza | Se borran el keyspace, el rol y los snapshots. Se espera a que los 3 nodos apliquen el borrado y se comprueba que ya no quede nada | al menos 30 segundos; no se ha medido |

**Usa el código de producción.** El script [`pruebas/carga/carga_maxima.py`](../../pruebas/carga/carga_maxima.py) no copia nada: importa el `Worker`, el `Store`, los lectores de logs, el parser, el detector y el verificador de `ingesta/` y `deteccion/`. Solo los envuelve para tomar el tiempo y para que escriban en otro lado. Las tablas salen de los mismos archivos de [`infra/cql/`](../../infra/cql/).

El script corre con los archivos que hay en la VM. Los consumidores reales corren con la copia que quedó dentro de su imagen de Docker. Si las dos copias son distintas, la prueba mide otro código. Por eso el paso 1 de la sección 6 las compara antes de empezar.

**Qué mide:**
- Entradas confirmadas por segundo, en total y en cada minuto.
- Cuántas veces es eso la llegada real del log, y la de los 4 logs juntos.
- Cuánto tarda una escritura (p50, p95 y p99).
- El atraso de los consumidores reales antes, durante y después.
- Si la ingesta real perdió algo: los faltantes que el verificador de producción contó en `ct.conteos_bucket` desde que empezó la prueba, y cuántos avisos dejó cada consumidor real.
- CPU, memoria disponible y disco.
- En qué se va el tiempo del consumidor: pedir el bloque, interpretarlo o escribirlo.

El reporte queda en `pruebas/resultados/<inicio>-carga-maxima.md`. Solo lleva conteos.

## 2. Por qué no puede tocar los datos reales

Todo lo real vive en el keyspace `ct`. La prueba escribe en `carga`. Hay tres barreras:

1. **La base de datos.** El consumidor de prueba entra con un rol nuevo, `carga_prueba`, que solo tiene permisos sobre `carga`. Si el código se equivocara, Cassandra rechazaría la escritura. El script lee los permisos del rol antes de usarlo y se detiene si ve alguno de más.
2. **La sesión.** Cada sentencia pasa por un filtro que cambia `ct.` por `carga.` y rechaza cualquier otro keyspace.
3. **La administración.** Crear y borrar solo se puede con una lista cerrada de sentencias. `DROP KEYSPACE ct` no está en la lista y los tests lo comprueban.

**Qué roles usa y para qué:**

| Rol | Para qué | Por qué ese |
|---|---|---|
| `admin_huella` | Crear y borrar `carga` y `carga_prueba`, y nada más | Es el único que puede: `ingestor`, `analista` y `ct_admin` solo tienen permisos dentro de `ct` ([`infra/init_db.py`](../../infra/init_db.py)) |
| `carga_prueba` | Toda la carga y la verificación | Se crea para la corrida con una contraseña al azar que solo vive en memoria. Se borra al final |
| `analista` | Leer el avance de los consumidores reales en `ct.checkpoints` y los conteos del verificador en `ct.conteos_bucket` | No puede escribir |

No se usa `ingestor` porque ese rol sí puede escribir en `ct`.

El script toma `CASS_ADMIN_PASS` y `CASS_ANALISTA_PASS` del `.env` de la VM. No las imprime.

## 3. Cuándo se detiene sola

Cada 30 segundos se revisa a producción. La carga se detiene si pasa cualquiera de estas cosas:

| Condición | Límite | De dónde sale el límite |
|---|---|---|
| Un consumidor real se atrasa de golpe | más de 150,000 entradas pendientes | El máximo del 9-dic, yendo al día, fue de 35,501 |
| Un consumidor real ya no se repone | unos 5 min seguidos con más de 10,000 pendientes. Se mide con el reloj, no con el número de muestras: si Docker está lento, cada muestra tarda más | Elephant publica a saltos, cada ~2 min: en 5 min un consumidor sano vuelve a ~0 |
| Poca memoria en la VM | menos de 2,048 MB disponibles | El mínimo del 9-dic fue de 10,170 MB |
| Un nodo de Cassandra se llena | 1.9 GiB de memoria anónima | El límite de la compuerta. El 9-dic el más lleno llegó a 1.57 GiB |
| Poco disco | 70 % usado | La alerta de disco del spec, sección 5.6 |
| Un contenedor se cae o se reinicia | cualquiera | |
| No se puede ver el atraso de los consumidores reales | 4 muestras seguidas, o si el hilo que vigila falla | Sin nadie mirando no hay carga |
| La última muestra ya es vieja | más de 120 segundos | El hilo que vigila puede estar vivo, pero atorado esperando a Docker o a un log |
| No se ve un contenedor, o no se puede leer la memoria de un nodo | 3 muestras seguidas | No poder medir no es lo mismo que estar bien |
| Se acaba el tiempo | 120 min | |
| Un error que no se arregla reintentando | el primero | |

Las cifras del 9-dic son de la [compuerta de capacidad](../../pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md). Los límites de 150,000, 10,000 y 2,048, los 120 segundos y las 3 y 4 muestras son una elección de este plan, no una medición.

Cuando se detiene por atraso, espera a que producción se reponga, verifica lo que alcanzó a escribir y limpia. El reporte sale como «no aprobada» y dice por qué.

La limpieza corre aunque el script falle a la mitad, aunque no se pueda escribir el reporte y aunque se caiga la sesión SSH. Hay una excepción: si el proceso muere de golpe (`kill -9`, o se apaga la VM), nadie limpia. En ese caso las filas de `carga` caducan solas a las 6 horas y lo demás se borra con la sección 8.

## 4. Duración, red y disco

Son estimaciones. Salen de lo que ya está medido en el repo.

**Velocidad esperada.** El 21-nov, el consumidor de Elephant confirmó 701,696 entradas en 764 segundos de trabajo sin descanso: 918 por segundo. Es un cálculo hecho para este plan con las líneas de [`capacidad-bloques.csv`](../../pruebas/resultados/2026-11-21-2146Z-capacidad-bloques.csv): los 27 tramos de 10 segundos o más con el mismo tamaño de log, contados hasta que al consumidor le faltan 256 entradas o menos. Si se cuenta hasta el último bloque de cada tramo salen 910 por segundo, porque el final incluye tiempo de espera. La mediana de esos tramos fue de 1,056 por segundo. El 9-dic, ya con el detector, un salto mediano de 28,777 entradas se escribió en 31 segundos: 928 por segundo ([compuerta](../../pruebas/resultados/2026-12-09-1643Z-capacidad-detector.md)). Nunca se ha medido si ese ritmo se sostiene una hora. Eso es lo que la prueba va a decir.

**Duración.** Mientras el consumidor se pone al día, Elephant sigue creciendo a 239.2 entradas por segundo ([medición del 18-nov](../../pruebas/resultados/2026-11-18-0900Z-tasa-resumen.md)).

| | Si escribe 918/s | Si escribe 1,056/s |
|---|---|---|
| Tiempo de carga | 74 min | 61 min |
| Entradas escritas en total | 4.06 millones | 3.88 millones |
| Red de bajada | 7.8 a 8.5 GB | 7.4 a 8.1 GB |
| Disco, con las 3 copias (cota alta) | 8.1 GB | 7.7 GB |

- **Corrida completa:** entre 75 y 90 minutos. En el peor caso, cerca de 2 horas y 20 minutos.
- **El ritmo mínimo para alcanzar la punta en 120 minutos es de 656 entradas por segundo.** Si escribe menos, se acaba el tiempo. La medición sirve igual, pero ese criterio sale como «no pasa».
- **Red:** se usó de 1,915 a 2,100 bytes por entrada de Elephant ([revisión del 16-nov](2026-11-16-revision-pre-ejecucion.md)). La ingesta normal baja unos 65 GB al día, según la misma revisión. La tabla de costos de [`infra/azure.md`](../../infra/azure.md) no tiene renglón de tráfico, así que el costo de la red no se revisó.
- **Disco:** se usó 664 bytes por entrada y por copia, también de la revisión del 16-nov. Esa medición incluía una tabla que ya no existe, así que sobra. El disco de la VM es de 256 GB. Cuánto está ocupado hoy no está en el repo: lo dice el ensayo.
- **Verificación:** la partición más grande que se ha leído completa dio 60,540 filas por segundo ([medición del 22-nov](../../pruebas/resultados/2026-11-22-1816Z-particion-por-dominio.md)). A ese ritmo, 4.06 millones tardan poco más de un minuto.

## 5. Cuándo correrla

**No puede coincidir con la corrida final de datos del miércoles 16-dic.** Las dos compiten por la misma máquina. El script se niega a empezar si Neo4j está prendido.

Propuesta, que decide André:
- **Martes 15 por la noche.** Queda margen para revisar la VM antes de la corrida final.
- **Si no se puede, el miércoles 16, después de que termine la corrida final** y de apagar Neo4j.

Dos cosas que conviene revisar antes:
- **El crédito de Azure.** [`infra/azure.md`](../../infra/azure.md) calcula que alcanza hasta ~16-dic. Si se acaba a media corrida, la VM puede quedar detenida. El saldo se ve en el portal.
- **Los créditos de CPU.** La VM garantiza ~40 % de CPU y lo demás sale de una reserva. El 9-dic la CPU promedió 25.6 % (cálculo con [`capacidad-host.csv`](../../pruebas/resultados/2026-12-09-1643Z-capacidad-host.csv)), así que debería haber reserva, pero no se ha medido cuánta. Desde la Mac:

```bash
az monitor metrics list -g huella-rg --resource huella-vm --resource-type Microsoft.Compute/virtualMachines \
  --metric "CPU Credits Remaining" --interval PT1H -o table
```

## 6. Comandos exactos

`<IP_VM>` es la dirección de la VM, igual que en `infra/azure.md`.

**Paso 1. En la Mac, desde la raíz del repo: comparar y copiar.** El primer comando no copia nada: solo lista qué archivos son distintos en la VM. Si aparece algo de `ingesta/`, `deteccion/`, `datos/estaticos/` o `infra/`, primero se entiende por qué. `datos/estaticos/` importa porque ahí están las reglas y las marcas del detector.

```bash
rsync -azcnR --itemize-changes --exclude __pycache__ -e "ssh -i ~/.ssh/huella_azure" \
  ingesta deteccion datos/estaticos infra pruebas huella@<IP_VM>:proyecto-bdnr/
rsync -az -e "ssh -i ~/.ssh/huella_azure" \
  pruebas/carga/carga_maxima.py huella@<IP_VM>:proyecto-bdnr/pruebas/carga/
```

No hace falta reconstruir ninguna imagen ni reiniciar ningún contenedor: el script corre en la VM, fuera de Docker.

Después, en la VM, se comprueba que los consumidores reales usan las mismas reglas. La versión lleva una huella de los catálogos, así que las dos líneas deben ser iguales:

```bash
cd ~/proyecto-bdnr
V='from deteccion.detector import cargar_detector; print(cargar_detector().version)'
~/.local/bin/uv run python -c "$V"                                          # la de la prueba
docker compose exec -T consumidor-elephant2027h1 python -c "$V"             # la de la imagen
```

Si son distintas, el resultado no describe a lo que está corriendo en producción, y hay que decirlo al citarlo.

**Paso 2. En la VM: el ensayo.** Tarda unos 2 minutos. Revisa las condiciones, observa a producción y lee 40 bloques del log sin guardarlos. No escribe nada.

```bash
cd ~/proyecto-bdnr
~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --ensayo
```

Debe terminar con «no se escribió nada; se puede correr». Si dice `PROBLEMA`, se arregla eso primero.

**Paso 3. En la VM: una corrida corta.** El ensayo no puede probar la creación ni la limpieza, porque no escribe. Esta corrida sí: son 100,000 entradas, unos 2 minutos y medio de carga y unos 15 minutos en total.

```bash
(nohup setsid sh -c '~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima \
    --atraso 100000 --minutos 10; echo "codigo $?"' > /tmp/carga-corta.log 2>&1 < /dev/null &)
tail -f /tmp/carga-corta.log | grep --line-buffered -v '"evento": "bloque"'
```

La última línea es el código de salida. No se conecta el script directo a `grep`: el código que se vería es el de `grep`.

Se sigue solo si el reporte dice «aprobada» y la última fila de la tabla dice que se borró todo. Este reporte es una prueba del script, no el resultado oficial.

**Paso 4. En la VM: la corrida completa.** Va fuera de la sesión SSH, para que un corte de red no la mate.

```bash
(nohup setsid sh -c '~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima \
    --log elephant2027h1 --atraso 3000000 --minutos 120; echo "codigo $?"' > /tmp/carga.log 2>&1 < /dev/null &)
tail -f /tmp/carga.log | grep --line-buffered -v '"evento": "bloque"'
```

Cada 30 segundos sale una línea con la CPU, la memoria, el disco y el atraso de cada consumidor real. Termina con «listo: …; veredicto: …» y una línea con el código de salida:

| Código | Qué quiere decir |
|---|---|
| 0 | Todo pasó |
| 1 | Algún criterio no pasó, o hubo un error. No quedó nada sin borrar |
| 2 | Quedó algo sin borrar, o no se pudo comprobar. La salida trae el comando exacto para borrarlo. Este código manda aunque también haya habido otro error |

**Paso 5. En la VM: comprobar la limpieza unos minutos después.** Siempre, aunque el paso 4 haya salido con 0. Un nodo lento puede aplicar el borrado, y guardar su copia, después que los otros dos.

```bash
~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --limpiar
```

Debe decir «no queda nada de carga».

**Paso 6. En la Mac: traer el reporte.** Antes del siguiente `rsync --delete` de `infra/azure.md`, que lo borraría de la VM.

```bash
rsync -az -e "ssh -i ~/.ssh/huella_azure" \
  'huella@<IP_VM>:proyecto-bdnr/pruebas/resultados/*-carga-maxima.md' pruebas/resultados/
```

## 7. Cómo abortar

En la VM:

```bash
pkill -TERM -f '^[^ ]*python[^ ]* -m pruebas.carga.carga_maxima'
tail -f /tmp/carga.log | grep --line-buffered -v '"evento": "bloque"'     # esperar a «listo» y al código
```

Termina el bloque en curso, se salta la verificación, limpia y escribe el reporte con lo que midió. Mientras limpia ya no hace caso a otra señal: es a propósito.

Solo si no responde: el mismo `pkill`, con `-KILL` en lugar de `-TERM`. Así no alcanza a limpiar, y hay que seguir con la sección 8.

## 8. Cómo deshacer

```bash
~/.local/bin/uv run --env-file .env python -m pruebas.carga.carga_maxima --limpiar
```

Borra `carga`, `carga_prueba` y los snapshots, y comprueba que ya no estén. Se puede repetir sin riesgo.

Si la corrida usó otros nodos, aquí van los mismos: `--limpiar --hosts 127.0.0.1`. El comando que imprime el script ya los lleva.

Los snapshots importan: Cassandra guarda una copia de cada tabla que se borra, y sin quitarla el disco no se libera.

Si el script no corre, a mano:

```bash
docker compose exec cassandra-1 cqlsh -u admin_huella      # pide CASS_ADMIN_PASS
#   DROP KEYSPACE IF EXISTS carga;
#   DROP ROLE IF EXISTS carga_prueba;
for n in cassandra-1 cassandra-2 cassandra-3; do
  docker compose exec -T $n nodetool clearsnapshot --all -- carga
  docker compose exec -T $n nodetool listsnapshots | grep -w carga     # no debe salir nada
done
```

En `ct` no hay nada que deshacer.

## 9. Qué puede salir mal

| Qué | Qué tan grave es | Qué pasa |
|---|---|---|
| Los consumidores reales se atrasan | Bajo. Un atraso no es una pérdida: el consumidor sigue desde su checkpoint | La carga se detiene sola. El reporte muestra si se repusieron |
| Un nodo de Cassandra se queda sin memoria | Medio. Docker lo reinicia, y con 2 nodos la ingesta siguió en la [prueba de caída](../../pruebas/resultados/2026-11-22-0335Z-caida-nodo.md) | Se detiene antes, en 1.9 GiB. El contenedor tiene 2,304 MiB |
| Las compactaciones se acumulan | Bajo. Cada nodo compacta de una en una ([`Dockerfile`](../../infra/cassandra/Dockerfile)) y `carga` se forma con `ct` | No se mide. Se ve con `nodetool compactionstats` |
| Se acaba la reserva de CPU | Medio. La VM baja a ~40 % hasta que se reponga | Se vería como atraso, y la carga se detiene |
| El log limita las peticiones | Bajo. El consumidor pide de a un bloque: unas 4 peticiones por segundo a 1,056 entradas por segundo. Sectigo publicó un límite de 3,000 por segundo ([README, sección 1.5](../../README.md#15-origen-y-autoría)) | Espera y reintenta, igual que en producción. El reporte cuenta los reintentos |
| Elephant se cae durante la prueba | Bajo para la base de datos | Se queda sin ver el atraso real y se detiene. Se repite con `--log parcelyard2027h1` |
| La VM no llega a las IPs internas de los 3 nodos | Ninguno: lo detecta el ensayo | Se usa `--hosts 127.0.0.1`. Todo entraría por `cassandra-1`, distinto a producción, y hay que decirlo al citar el resultado |
| La limpieza falla | Medio. Queda disco ocupado | Sale con 2 y dice qué faltó. Las filas caducan a las 6 h, pero los snapshots no |

## 10. Cómo leer el resultado

«Aprobada» quiere decir ocho cosas:

1. El consumidor de prueba alcanzó la punta del log.
2. El consumidor de prueba no perdió ninguna entrada.
3. El detector trabajó sin errores. Con errores, escribir cuesta menos y el ritmo no es el de producción.
4. Los consumidores reales siguieron al día.
5. La ingesta real no perdió ninguna entrada, según su propio verificador.
6. Ningún contenedor se cayó ni se reinició.
7. La memoria y el disco quedaron dentro de los límites.
8. No quedó nada de la prueba.

Si algo no se pudo medir, ese criterio sale como «no pasa» y dice «no se midió».

El criterio 5 puede fallar por algo ajeno a la prueba. Un bucket que tardó más de 24 horas en llenarse sale con faltantes que no lo son, porque sus primeras filas ya caducaron. Ya pasó una vez con los logs 2027h2 ([commit `d6cf6c2`](https://github.com/ITAM-COM-22102-001-Equipo1/proyecto-final/commit/d6cf6c272cb3112301beb171592faeab442f31e0)). El reporte trae los faltantes por log para poder distinguirlo.

Lo que el resultado **no** dice:
- **No es el techo de Cassandra.** Es el máximo de un consumidor que hace una cosa a la vez. El reporte trae en qué se fue el tiempo, para saber qué lo limita.
- **No es un clúster de 3 máquinas.** Los 3 nodos, el consumidor de prueba y los reales comparten una VM.
- **Solo se cuentan los índices de `entradas`.** `por_dominio` no tiene verificación propia, igual que en producción.
- **De la ingesta real solo se sabe lo que el verificador alcanzó a contar.** Los buckets que no se habían llenado al terminar la prueba no entran.
- **Las señales que salgan no valen.** `carga` empieza vacío y el detector no ve la historia de cada dominio. Solo corre para que el costo sea el real. El reporte no las cuenta.

## 11. Qué falta probar

Los [tests](../../pruebas/unit/test_carga_maxima.py) corren el `Worker`, el `Store` y el verificador reales contra una Cassandra falsa en memoria. Estas cosas solo las puede confirmar la VM:

| Supuesto | Dónde se confirma |
|---|---|
| La VM llega directo a `10.77.0.11`, `.12` y `.13` | Ensayo |
| Se leen el atraso, la CPU, la memoria y el disco | Ensayo |
| `docker inspect` responde en menos de 10 segundos con la máquina ocupada | Corrida corta |
| `nodetool describecluster` muestra el acuerdo de esquema como lo espera el script | Corrida corta |
| `docker compose logs` deja leer los avisos de los consumidores reales | Corrida corta |
| Cassandra acepta crear las tablas, el rol y los permisos como se pensó | Corrida corta |
| `clearsnapshot` funciona sobre un keyspace que ya se borró (en el repo solo se ha usado con uno que existe, `demo`) | Corrida corta |
| El ritmo se sostiene más de una hora | Corrida completa |

## 12. Para la lista del miércoles

- [ ] La prueba no está corriendo (`tail -2 /tmp/carga.log` trae el veredicto y el código) antes de prender Neo4j.
- [ ] No quedó nada: `--limpiar`, corrido unos minutos después, dice «no queda nada de carga».
- [ ] El reporte ya está en la Mac antes del `rsync --delete`.
- [ ] Con el resultado a la vista se actualizan [`docs/arquitectura.md`](../arquitectura.md) (secciones 3 y 9, que hoy dicen que la carga máxima no se midió) y la etapa 3 del README. Si no se corre, esas secciones se quedan como están.

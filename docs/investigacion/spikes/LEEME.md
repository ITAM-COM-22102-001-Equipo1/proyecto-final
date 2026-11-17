# Spikes de la revisión previa a la ejecución

Experimentos desechables del 16-nov-2026. Se corrieron para comprobar supuestos del diseño antes de empezar el Plan 1. No son código del proyecto y no se mantienen. La suite no los corre porque `pytest` solo busca en `pruebas/`.

Las conclusiones están en [`../2026-11-16-revision-pre-ejecucion.md`](../2026-11-16-revision-pre-ejecucion.md), sección "Spikes". Esta carpeta guarda la evidencia cruda de 2 de los 6 spikes del reporte:

- `spike-cassandra-3-nodos/`: clúster de 3 nodos de Cassandra 5.0.9 en el Docker de la Mac. Cubre el arranque, los roles, un nodo caído con LOCAL_QUORUM, los hints, el repair y la memoria. Es la base de la Tarea 7, de D13 y del plan B sin VM.
- `spike-neo4j-gds/`: Neo4j 5.26 Community con GDS fijo y en modo de solo lectura. Cubre el tag de la imagen, la memoria y la verificación de GDS. Es la base de la Tarea 7b (D12).

Antes de subirlos, las contraseñas de prueba se cambiaron por `<contraseña-de-prueba>`. Algunas rutas absolutas apuntan a la carpeta temporal donde se corrieron.

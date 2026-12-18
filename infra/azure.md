# VM de producción en Azure

Guía para crear, desplegar y mantener la VM del proyecto. Sustituye a la de Oracle: el 18-nov Oracle rechazó la tarjeta en la verificación de identidad y no se pudo abrir la cuenta. Todo corre con Docker Compose, así que la arquitectura no cambia con el proveedor.

Los comandos se corren desde la Mac (con la CLI `az`, instalada con `brew install azure-cli`) salvo donde dice "en la VM". `<IP_VM>` y `<TU_IP>` se sustituyen por los valores reales; no se versionan.

## 1. Cuenta y suscripción

- **Oferta:** Azure for Students. No pide tarjeta: verifica el estatus de estudiante con el correo del ITAM. Da US$100 de crédito por 12 meses (vence el 21-nov-2027).
- **Cuando se acaba el crédito**, Azure deshabilita la suscripción y sus recursos; no cobra nada. Para seguir hay que pasar a pago por uso ([documentación](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/azurestudents-subscription-disabled)). La del proyecto ya pasó: el 17-dic, `az rest` sobre la suscripción dio `quotaId` `PayAsYouGo_2014-09-01`, sin límite de gasto y habilitada. El nombre visible todavía dice «Azure for Students»; lo que cuenta es el `quotaId`.
- **Regiones permitidas** (política "Allowed resource deployment regions" de la suscripción): `chilecentral`, `westus`, `brazilsouth`, `canadacentral` y `northcentralus`. México no está.
- **Cuota:** 6 vCPU por región en total. Por familia, `standardBpsv2Family` tiene 10; las familias Epsv5/Epsv6 (ARM de memoria) tienen 0.

```bash
az login                                   # abre el navegador; se entra con la cuenta del ITAM
az policy assignment list --query "[].parameters.listOfAllowedLocations.value" -o json
az vm list-usage --location northcentralus -o table
for p in Microsoft.Compute Microsoft.Network Microsoft.Storage; do az provider register -n $p; done   # una vez por suscripción
```

## 2. Elección de la VM

`Standard_B4ps_v2` en `northcentralus`: ARM64 (como la Mac M2 y como la A1 de Oracle que se planeó), 4 vCPU *burstable* con ~40 % garantizado (~1.6 núcleos sostenidos, hasta 4 en picos) y 16 GB de RAM.

| Opción considerada | Por qué no |
|---|---|
| `E2ps_v6` (ARM, 2 vCPU, 16 GB, US$0.092/h) | La familia tiene cuota 0 en la suscripción |
| `E2as_v4` (x86, 2 vCPU fijos, 16 GB, US$0.126/h) | Un solo núcleo físico con dos hilos y arquitectura distinta a la de la Mac, donde se probaron las imágenes |
| Tamaños de 8 GB (`B2ms`) | Los 3 nodos de Cassandra con el perfil de D7 ocupan ~6.9 GB |

Riesgo conocido: si la ingesta 24/7 pasa del ~40 % de CPU, se agotan los créditos de la VM *burstable* y se frena. La compuerta de la Tarea 7 mide la CPU; si falla, se recrea como `E2as_v4` (~1 h).

**Costo** (precios de lista de `northcentralus`, consultados el 21-nov-2026 en la API pública de precios de Azure (Retail Prices API)):

| Concepto | Precio | Al día |
|---|---|---|
| VM `B4ps_v2` | US$0.134/h | US$3.22 |
| Disco Standard SSD E15 (256 GB) | US$19.20/mes | US$0.64 |
| IP pública estática Standard | US$0.005/h | US$0.12 |
| **Total** | | **~US$3.98** |

Con US$100, prendida 24/7 desde el 21-nov, alcanza hasta ~16-dic.

## 3. Crear la VM

```bash
ssh-keygen -t ed25519 -f ~/.ssh/huella_azure -N "" -C "huella-azure"   # llave solo para esta VM
curl -s https://api.ipify.org                                           # <TU_IP>

az group create -n huella-rg -l northcentralus
az network nsg create -g huella-rg -n huella-nsg
az network nsg rule create -g huella-rg --nsg-name huella-nsg -n ssh-solo-andre --priority 100 \
  --direction Inbound --access Allow --protocol Tcp --destination-port-ranges 22 \
  --source-address-prefixes <TU_IP>/32

az vm create -g huella-rg -n huella-vm \
  --image Canonical:ubuntu-24_04-lts:server-arm64:latest \
  --size Standard_B4ps_v2 \
  --admin-username huella --ssh-key-values ~/.ssh/huella_azure.pub \
  --os-disk-size-gb 256 --storage-sku StandardSSD_LRS --os-disk-delete-option Delete \
  --public-ip-sku Standard --public-ip-address-allocation static \
  --nsg huella-nsg --nic-delete-option Delete
```

El único puerto abierto es el 22, y solo desde `<TU_IP>`. Cassandra y Neo4j publican sus puertos solo en `127.0.0.1` de la VM; para usarlos desde la Mac se abre un túnel SSH (`ssh -L 7474:127.0.0.1:7474 ...`).

**Si cambia tu IP** (el proveedor de internet la puede cambiar), SSH da *timeout*. Se arregla con:

```bash
az network nsg rule update -g huella-rg --nsg-name huella-nsg -n ssh-solo-andre \
  --source-address-prefixes "$(curl -s https://api.ipify.org)/32"
```

**Presupuesto:** `huella-credito`, US$100 anual, con alertas por correo al dueño de la suscripción al 50 %, 75 % y 90 % del gasto real. Se creó con `az rest` contra `Microsoft.Consumption/budgets` (api-version 2023-05-01).

Primer arranque, comprobado: `aarch64`, Ubuntu 24.04.5, 4 vCPU, 15.9 GB, 247 GB libres en `/`, sin swap y `vm.max_map_count = 1048576` (el valor que pide Cassandra; no hay que cambiarlo).

## 4. Docker (en la VM)

Instalar Docker es lo único que se hace con `sudo`; después todo corre sin él. Se descartó Docker *rootless*: en Ubuntu 24.04 igual necesita root para sus prerrequisitos (perfil de AppArmor porque `kernel.apparmor_restrict_unprivileged_userns = 1`, el paquete `uidmap` y `enable-linger`), agrega una red en espacio de usuario más lenta y nunca se probó con los 3 nodos. Estar en el grupo `docker` equivale a ser root en la VM; se compensa con que solo se entra por SSH, con llave y desde una IP.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
# Rotación de logs por defecto del host. infra/compose.yml ya fija su propio tope (driver local, 20m×3,
# cambio [17]) en cada servicio; esto cubre cualquier contenedor que se corra fuera del compose.
printf '%s\n' '{' '  "log-driver": "json-file",' '  "log-opts": {"max-size": "20m", "max-file": "5"}' '}' | sudo tee /etc/docker/daemon.json
sudo systemctl restart docker
sudo usermod -aG docker huella     # vale desde la siguiente sesión de SSH
```

Versiones instaladas el 21-nov: Docker Engine 29.10.0 y Docker Compose v5.8.0.

## 5. Despliegue

El código llega por `rsync`, sin credenciales de GitHub en la VM (cambio [6] de la revisión). Los resultados regresan por `rsync` y se commitean en la Mac.

```bash
# En la Mac, desde la raíz del repo (el orden importa: rsync usa la primera regla que coincide)
rsync -az --delete -e "ssh -i ~/.ssh/huella_azure" \
  --include .env.example --exclude .venv --exclude .env --exclude '.env.*' --exclude .git \
  --exclude __pycache__ --exclude .pytest_cache --exclude .superpowers \
  --exclude datos/privado --exclude datos/descargas \
  ./ huella@<IP_VM>:proyecto-bdnr/
```

En la VM, una sola vez: el `.env` se genera ahí mismo con contraseñas nuevas, así que ninguna contraseña viaja por la red.

```bash
cd proyecto-bdnr
bash infra/generar_env.sh
sed -i 's#^COMPOSE_FILE=.*#COMPOSE_FILE=infra/compose.yml#; s#^CASS_HOSTS=.*#CASS_HOSTS=127.0.0.1#' .env
curl -LsSf https://astral.sh/uv/install.sh | sh      # sin sudo, en ~/.local/bin
~/.local/bin/uv sync --frozen
```

Arranque, desde la raíz del repo en la VM y en este orden:

```bash
docker compose up -d --build --wait --wait-timeout 900 cassandra-1 cassandra-2 cassandra-3
docker compose exec -T cassandra-1 nodetool status          # 3 nodos UN en dc1
~/.local/bin/uv run --env-file .env python infra/init_db.py --rf 3
docker compose exec -T cassandra-1 nodetool repair -full system_auth
~/.local/bin/uv run --env-file .env pytest -m integration pruebas/integracion/test_roles.py -v
docker compose run --rm consumidor-elephant2027h1 --log elephant2027h1 --crear-checkpoint punta
docker compose run --rm consumidor-parcelyard2027h1 --log parcelyard2027h1 --crear-checkpoint punta
docker compose up -d consumidor-elephant2027h1 consumidor-parcelyard2027h1 verificador
```

En la VM nunca se corre la carpeta `pruebas/integracion` completa ni el `init_db` de la Mac (`--rf 1 --ttl 7200`).

Shards 2027h2 (9-dic). Desde el 13-dic los certificados de 200 días vencen a partir del 1-jul-2027 y van a 2027h2. Ese día tenían 34,918 (Elephant) y 12,206 (ParcelYard) entradas, así que el checkpoint va desde 0 y no desde la punta:

```bash
docker compose build consumidor-elephant2027h2 consumidor-parcelyard2027h2 verificador   # la lista de logs va dentro de la imagen
docker compose run --rm consumidor-elephant2027h2 --log elephant2027h2 --crear-checkpoint 0
docker compose run --rm consumidor-parcelyard2027h2 --log parcelyard2027h2 --crear-checkpoint 0
docker compose up -d consumidor-elephant2027h2 consumidor-parcelyard2027h2 verificador   # el verificador se recrea con los 4 logs
```

### Neo4j (bajo demanda)

Neo4j arranca en solo lectura salvo que `NEO4J_SOLO_LECTURA` esté definida y vacía; cambiar de modo recrea el contenedor y `/data` se conserva. Esos son los únicos dos valores válidos: el valor se pasa tal cual a `server.databases.read_only`, que es una lista de nombres de base, así que `NEO4J_SOLO_LECTURA=true` dejaría `neo4j` en escritura. Nunca se pone en el `.env`. El esquema y el fixture de los tests se aplican una vez, en escritura (hecho el 21-nov; salida en `pruebas/resultados/2026-11-21-2356Z-neo4j-esquema.txt`):

```bash
NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j     # escritura
for s in esquema fixture_acceso verificar_gds; do
  docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/$s.cypher
done
docker compose --profile analisis up -d --wait neo4j                         # de vuelta a solo lectura
~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v   # control de accesos (Tarea 7b)
```

Los tests exigen la base en solo lectura y fallan antes de intentar escribir si no lo está.

Carga real del grafo (Plan 3, Tarea 6). Antes, `free -m`: la columna `available` debe ser ≥ 4096. El mapa de emisores se completa con los CN nuevos (las filas que ya están, revisadas por André, se conservan tal cual) y se trae a la Mac, porque el siguiente `rsync --delete` lo borraría; la carga necesita `datos/privado/limpios/` (Tarea 4) y la base en escritura. El bloque va encadenado con `&&`: si un paso falla, no sigue (y la base no vuelve a solo lectura hasta que se revise). `--hasta` (UTC con zona) fija hasta cuándo se lee el stream; en la corrida final es la misma hora que reciben las consultas. `--desde` (UTC con zona) corta solo `senales` (no `gob_mx`, que conserva su ventana para la consulta 4) y es el `desde` del primer régimen de `analisis/regimenes.yaml` (hoy `2026-12-10T00:00Z`); así el grafo, las llaves compartidas y la consulta 1 cubren las mismas filas que el resto de las consultas:

```bash
~/.local/bin/uv run --env-file .env python -m procesamiento.emisores &&     # completa datos/estaticos/emisores.csv
NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j &&  # escritura
docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/esquema.cypher &&
~/.local/bin/uv run --env-file .env python -m procesamiento.cargar_neo4j --limpios datos/privado/limpios \
  --reemplazar --desde 2026-12-10T00:00Z --hasta AAAA-MM-DDTHH:MMZ \
  --reporte pruebas/resultados/AAAA-MM-DD-HHMMZ-carga-neo4j.md &&
docker compose --profile analisis up -d --wait neo4j &&                      # de vuelta a solo lectura
~/.local/bin/uv run --env-file .env pytest -m neo4j pruebas/integracion_neo4j -v
docker compose --profile analisis stop neo4j
```

`cargar_neo4j` sale con 3 si la base está en solo lectura y con 2 si ya hay nodos del modelo y no se pidió `--reemplazar` (en ninguno de los dos casos escribe); con 1 si `emisores.csv` o `dependencias_gobmx.csv` no pasan su revisión, si el mapa revisado contradice los contratos o si lo creado en la base no es lo mandado. `--reemplazar` borra solo las etiquetas del modelo, en lotes de 10,000 y en transacciones implícitas; nunca el fixture `:PruebaAcceso`. El reporte lleva solo conteos de lo creado; los de `:Proveedor` y `EN_69B` pasan por la regla de celdas, y la pantalla no los suma. El nodo `(:Carga {id: "actual"})` guarda los sha256 de `exclusiones_wcc.txt`, `emisores.csv` y `dependencias_gobmx.csv`, `MAX_DOMINIOS_POR_CERT`, `MAX_DOMINIOS_POR_LLAVE`, la regla del recuento, el umbral, las opciones de D28 y D29, `VERSION_CODIGO`, `desde` y `hasta`; `test_grafo_cargado_con_la_configuracion_actual` falla si alguno cambió desde la carga, y `analisis.consultas` sale con 1 sin escribir nada si alguno no coincide con su corrida (`desde` con el del primer régimen, `hasta` con su `--hasta`).

Compuerta de capacidad con `--neo4j`. El grafo sintético se carga antes y se borra al final, en escritura; la compuerta corre en solo lectura, porque `carga_wcc.cypher` solo usa `stats`, `stream` y `mutate`. Son dos bloques separados por la hora de medición; cada uno se pega por separado.

Antes:

```bash
NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j
docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/carga_sintetica.cypher
docker compose --profile analisis up -d --wait neo4j                         # solo lectura para la compuerta
nohup setsid bash pruebas/carga/muestrear_capacidad.sh 60 --neo4j > /tmp/capacidad.log 2>&1 < /dev/null &
```

Al terminar (cuando `/tmp/capacidad.log` dice `listo`, ~61 min después):

```bash
NEO4J_SOLO_LECTURA= docker compose --profile analisis up -d --wait neo4j
docker compose exec -T neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" --format plain' < infra/neo4j/borrar_sintetica.cypher
docker compose --profile analisis up -d --wait neo4j                         # de vuelta a solo lectura
~/.local/bin/uv run python pruebas/carga/resumir_capacidad.py pruebas/resultados/<inicio>-capacidad
```

### Sharding visible (D13)

Keyspace `demo` con RF 2 y 10,000 dominios reales de `ct.por_dominio`, más `status`, `ring`, `describering`, `tablestats` y `getendpoints`. La tabla caduca en 24 h, así que se vuelve a correr antes de mostrarlo (vacía la tabla y la llena de nuevo en menos de un minuto):

```bash
~/.local/bin/uv run --env-file .env python infra/demo_sharding.py   # escribe pruebas/resultados/<inicio>-sharding.md
```

### Caída de un nodo (Tarea 7 Step 6c)

Mata `cassandra-2` con SIGKILL, lo deja 10 minutos caído con la ingesta real corriendo, lo arranca y comprueba que no se perdió nada: el verificador, un conteo en ALL, los hints y `repair --preview` (que solo compara las réplicas). Tarda ~30 min. Va fuera de la sesión SSH, para que un corte de red no deje el nodo caído; conviene correr antes un ensayo, que hace todo menos matar el nodo:

```bash
~/.local/bin/uv run --env-file .env python pruebas/recuperacion/caida_nodo.py --ensayo --minutos 2   # ~10 min, no toca nada
(nohup setsid ~/.local/bin/uv run --env-file .env python pruebas/recuperacion/caida_nodo.py --minutos 10 \
    > /tmp/caida.log 2>&1 < /dev/null &)
tail -f /tmp/caida.log                                    # termina con "listo: ...; veredicto: ..."
```

No toca nada si no están los 3 nodos UN, si hay hints pendientes, si falta un consumidor o el verificador, o si ya hay otra corrida. El nodo se arranca solo aunque el script falle; si la VM se reinicia a media prueba, se arranca a mano con `docker compose start cassandra-2`, y si pasó más de 3 h caído (`max_hint_window`), con un `nodetool repair -full ct` después.

## 6. Apagar y borrar

- **Detener la VM sin perder datos:** `az vm deallocate -g huella-rg -n huella-vm`. Deja de cobrar la VM, pero el disco (~US$0.64/día) y la IP (~US$0.12/día) siguen cobrando.
- **Borrar todo** (VM, disco, IP, red y firewall): `az group delete -n huella-rg --yes`. Es irreversible; antes se respaldan las tablas sin TTL.

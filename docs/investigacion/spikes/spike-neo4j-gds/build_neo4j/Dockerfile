# infra/neo4j/Dockerfile: Neo4j 5.26 Community con GDS fijado (sin descarga al arrancar)
FROM neo4j:5.26.33-community
ADD --checksum=sha256:30e5e573425e6884bb84b34222add22bda3b3ff5f821778619e21a5d24dbb3f4 --chmod=644 \
    https://graphdatascience.ninja/neo4j-graph-data-science-2.13.15.jar \
    /var/lib/neo4j/plugins/neo4j-graph-data-science-2.13.15.jar
ENV NEO4J_dbms_security_procedures_unrestricted=gds.*

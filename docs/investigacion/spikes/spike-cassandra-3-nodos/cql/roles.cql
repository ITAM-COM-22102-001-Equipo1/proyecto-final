-- Roles y permisos del Plan 1, Tarea 3, Step 4. Las contraseñas las interpola el driver
-- (parámetros con nombre del lado del cliente), así que no hay que escapar comillas a mano.
CREATE ROLE IF NOT EXISTS ingestor WITH PASSWORD = %(CASS_INGESTOR_PASS)s AND LOGIN = true;
CREATE ROLE IF NOT EXISTS analista WITH PASSWORD = %(CASS_ANALISTA_PASS)s AND LOGIN = true;
CREATE ROLE IF NOT EXISTS ct_admin WITH PASSWORD = %(CASS_CTADMIN_PASS)s AND LOGIN = true;
GRANT MODIFY ON KEYSPACE ct TO ingestor;
GRANT SELECT ON KEYSPACE ct TO ingestor;
GRANT SELECT ON KEYSPACE ct TO analista;
GRANT ALL PERMISSIONS ON KEYSPACE ct TO ct_admin;

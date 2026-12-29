DO $$
BEGIN
 EXECUTE format('CREATE ROLE replyguard_app LOGIN PASSWORD %L',pg_read_file('/run/secrets/app'));
 EXECUTE format('CREATE ROLE replyguard_migrate LOGIN PASSWORD %L',pg_read_file('/run/secrets/migration'));
END $$;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT ON DATABASE template1 FROM PUBLIC;
CREATE DATABASE replyguard OWNER replyguard_migrate;
REVOKE ALL ON DATABASE replyguard FROM PUBLIC;
GRANT CONNECT ON DATABASE replyguard TO replyguard_app;
\connect replyguard
CREATE EXTENSION vector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO replyguard_app;
ALTER DEFAULT PRIVILEGES FOR ROLE replyguard_migrate IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO replyguard_app;
ALTER DEFAULT PRIVILEGES FOR ROLE replyguard_migrate IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO replyguard_app;

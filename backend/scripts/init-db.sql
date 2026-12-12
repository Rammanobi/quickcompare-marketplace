-- Runs once when the local container is first created.
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE DATABASE qcommerce_test;
\connect qcommerce_test
CREATE EXTENSION IF NOT EXISTS pg_trgm;

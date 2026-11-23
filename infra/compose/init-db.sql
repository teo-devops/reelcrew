CREATE DATABASE lakefs;
CREATE DATABASE langfuse;   -- trazas de agentes (Langfuse)
\c studio
CREATE EXTENSION IF NOT EXISTS vector;

-- Catálogo de búsqueda semántica sobre silver (embeddings de frames/transcripciones)
CREATE TABLE IF NOT EXISTS asset_index (
  id           BIGSERIAL PRIMARY KEY,
  project      TEXT NOT NULL,
  asset_path   TEXT NOT NULL,          -- ruta lakeFS (silver/...)
  t_start      DOUBLE PRECISION,
  t_end        DOUBLE PRECISION,
  kind         TEXT NOT NULL,          -- frame | transcript | scene
  text         TEXT,
  tags         JSONB DEFAULT '{}'::jsonb,
  embedding    vector(1024),
  created_at   TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS asset_index_project ON asset_index(project);
CREATE INDEX IF NOT EXISTS asset_index_emb ON asset_index USING hnsw (embedding vector_cosine_ops);

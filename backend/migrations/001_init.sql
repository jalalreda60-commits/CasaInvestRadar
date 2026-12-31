-- Casa Invest Radar — schéma initial PostgreSQL
CREATE TABLE users (
  id BIGSERIAL PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  is_admin BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE auth_tokens (
  token_hash TEXT PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE profiles (
  user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  data JSONB NOT NULL DEFAULT '{}'::jsonb,
  confirmed BOOLEAN NOT NULL DEFAULT FALSE,
  version INT NOT NULL DEFAULT 0,
  confirmed_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE instruments (
  ticker TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  sector TEXT NOT NULL,
  is_bank BOOLEAN NOT NULL DEFAULT FALSE,
  aliases JSONB NOT NULL DEFAULT '[]'::jsonb,
  ir_domains JSONB NOT NULL DEFAULT '[]'::jsonb,
  peer_group TEXT,
  listed BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE bars (
  ticker TEXT NOT NULL,
  session_date DATE NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('cloture_officielle','intraday')),
  open NUMERIC,
  close NUMERIC NOT NULL,
  volume BIGINT NOT NULL DEFAULT 0,
  traded_value NUMERIC NOT NULL DEFAULT 0,
  source_type TEXT NOT NULL,
  observed_at TIMESTAMPTZ NOT NULL,
  available_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (ticker, session_date, kind)
);
CREATE TABLE corporate_actions (
  id BIGSERIAL PRIMARY KEY,
  ticker TEXT NOT NULL,
  ex_date DATE NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('division','dividende')),
  ratio NUMERIC,
  amount NUMERIC,
  claim_id BIGINT,
  UNIQUE (ticker, ex_date, kind)
);
CREATE TABLE fundamentals (
  ticker TEXT NOT NULL,
  period TEXT NOT NULL,
  basis TEXT NOT NULL,
  data JSONB NOT NULL,
  published_at TIMESTAMPTZ NOT NULL,
  source_url TEXT,
  PRIMARY KEY (ticker, period, basis)
);
CREATE TABLE peer_groups (
  name TEXT PRIMARY KEY,
  tickers JSONB NOT NULL,
  basis TEXT NOT NULL,
  description TEXT NOT NULL
);
CREATE TABLE claims (
  id BIGSERIAL PRIMARY KEY,
  ticker TEXT NOT NULL,
  claim_type TEXT NOT NULL,
  stage TEXT,
  fields JSONB NOT NULL DEFAULT '{}'::jsonb,
  event_date DATE,
  material BOOLEAN NOT NULL DEFAULT TRUE,
  status TEXT NOT NULL DEFAULT 'À confirmer',
  status_reason TEXT NOT NULL DEFAULT '',
  confirmed_fields JSONB NOT NULL DEFAULT '{}'::jsonb,
  supersedes BIGINT,
  superseded_by BIGINT,
  retracted BOOLEAN NOT NULL DEFAULT FALSE,
  version INT NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE evidence (
  id BIGSERIAL PRIMARY KEY,
  claim_id BIGINT NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  url TEXT NOT NULL,
  declared_kind TEXT NOT NULL DEFAULT 'inconnu',
  reputable BOOLEAN NOT NULL DEFAULT FALSE,
  origin_ref TEXT,
  passage TEXT,
  document_page TEXT,
  accessible BOOLEAN NOT NULL DEFAULT FALSE,
  is_screenshot BOOLEAN NOT NULL DEFAULT FALSE,
  stance TEXT NOT NULL DEFAULT 'supporte',
  field_values JSONB NOT NULL DEFAULT '{}'::jsonb,
  lang TEXT,
  published_at TIMESTAMPTZ,
  retrieved_at TIMESTAMPTZ NOT NULL,
  raw_text TEXT
);
CREATE TABLE claim_history (
  id BIGSERIAL PRIMARY KEY,
  claim_id BIGINT NOT NULL,
  status TEXT NOT NULL,
  reason TEXT NOT NULL,
  snapshot JSONB NOT NULL,
  at TIMESTAMPTZ NOT NULL
);
CREATE TABLE news_events (
  id BIGSERIAL PRIMARY KEY,
  event_key TEXT UNIQUE NOT NULL,
  tickers JSONB NOT NULL DEFAULT '[]'::jsonb,
  sector TEXT,
  event_type TEXT,
  event_date DATE,
  headline TEXT NOT NULL,
  summary_fr TEXT,
  access_note TEXT,
  source_class TEXT NOT NULL,
  material BOOLEAN NOT NULL DEFAULT FALSE,
  first_published_at TIMESTAMPTZ,
  current_published_at TIMESTAMPTZ,
  detected_at TIMESTAMPTZ NOT NULL,
  version INT NOT NULL DEFAULT 1,
  claim_id BIGINT
);
CREATE TABLE news_articles (
  id BIGSERIAL PRIMARY KEY,
  url TEXT UNIQUE NOT NULL,
  domain TEXT NOT NULL,
  source_name TEXT NOT NULL,
  source_class TEXT NOT NULL,
  headline TEXT NOT NULL,
  published_at TIMESTAMPTZ,
  detected_at TIMESTAMPTZ NOT NULL,
  lang TEXT,
  accessible BOOLEAN NOT NULL DEFAULT FALSE,
  body TEXT,
  tickers JSONB NOT NULL DEFAULT '[]'::jsonb,
  event_type TEXT,
  event_date DATE,
  origin_ref TEXT,
  event_id BIGINT REFERENCES news_events(id)
);
CREATE TABLE event_versions (
  id BIGSERIAL PRIMARY KEY,
  event_id BIGINT NOT NULL,
  version INT NOT NULL,
  article_id BIGINT NOT NULL,
  published_at TIMESTAMPTZ,
  at TIMESTAMPTZ NOT NULL
);
CREATE TABLE signals (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ticker TEXT NOT NULL,
  horizon TEXT NOT NULL,
  label TEXT NOT NULL,
  actionable BOOLEAN NOT NULL DEFAULT FALSE,
  score DOUBLE PRECISION,
  payload JSONB NOT NULL,
  payload_hash TEXT NOT NULL,
  claim_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  profile_version INT NOT NULL,
  config_version TEXT NOT NULL,
  revision INT NOT NULL DEFAULT 1,
  delivered BOOLEAN NOT NULL DEFAULT FALSE,
  status TEXT NOT NULL DEFAULT 'actif',
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL,
  UNIQUE (user_id, ticker, horizon)
);
CREATE TABLE signal_versions (
  id BIGSERIAL PRIMARY KEY,
  signal_id BIGINT NOT NULL,
  revision INT NOT NULL,
  label TEXT NOT NULL,
  payload JSONB NOT NULL,
  reason TEXT NOT NULL,
  at TIMESTAMPTZ NOT NULL
);
CREATE TABLE alerts (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('information','entree','revision','prix')),
  dedupe_key TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'en_attente',
  signal_id BIGINT,
  signal_revision INT,
  event_id BIGINT,
  ticker TEXT,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  open_target TEXT,
  created_at TIMESTAMPTZ NOT NULL,
  sent_at TIMESTAMPTZ,
  read_at TIMESTAMPTZ,
  cancel_reason TEXT,
  UNIQUE (user_id, dedupe_key)
);
CREATE TABLE alert_settings (
  user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  data JSONB NOT NULL
);
CREATE TABLE holdings (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ticker TEXT NOT NULL,
  quantity NUMERIC,
  avg_price NUMERIC,
  fees NUMERIC NOT NULL DEFAULT 0,
  amount_mad NUMERIC NOT NULL,
  realized_pnl NUMERIC NOT NULL DEFAULT 0,
  invalidation_price NUMERIC,
  opened_at DATE
);
CREATE TABLE thesis_notes (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ticker TEXT NOT NULL,
  note TEXT NOT NULL,
  at TIMESTAMPTZ NOT NULL
);
CREATE TABLE watchlist (
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ticker TEXT NOT NULL,
  PRIMARY KEY (user_id, ticker)
);
CREATE TABLE sources (
  id BIGSERIAL PRIMARY KEY,
  owner_user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  provider TEXT,
  url TEXT,
  tier TEXT NOT NULL DEFAULT 'large',
  enabled BOOLEAN NOT NULL DEFAULT FALSE,
  verified_live BOOLEAN NOT NULL DEFAULT FALSE,
  requires_paid BOOLEAN NOT NULL DEFAULT FALSE,
  can_read TEXT NOT NULL DEFAULT '',
  refresh_limit TEXT NOT NULL DEFAULT '',
  availability TEXT NOT NULL DEFAULT 'disponible',
  status TEXT NOT NULL DEFAULT 'jamais vérifiée',
  last_success_at TIMESTAMPTZ,
  last_attempt_at TIMESTAMPTZ,
  last_error TEXT,
  next_check_at TIMESTAMPTZ,
  failures INT NOT NULL DEFAULT 0,
  issuer_domains JSONB NOT NULL DEFAULT '[]'::jsonb
);
CREATE TABLE source_tokens (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  enc_token TEXT NOT NULL,
  scopes TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  UNIQUE (user_id, provider)
);
CREATE TABLE oauth_states (
  state TEXT PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  verifier TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE push_tokens (
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (user_id, token)
);
CREATE TABLE worker_status (
  id INT PRIMARY KEY DEFAULT 1,
  last_heartbeat TIMESTAMPTZ,
  last_eod_at TIMESTAMPTZ,
  next_eod_at TIMESTAMPTZ,
  info JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE jobs (
  id BIGSERIAL PRIMARY KEY,
  kind TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'en_attente',
  created_at TIMESTAMPTZ NOT NULL,
  done_at TIMESTAMPTZ
);
CREATE TABLE paper_decisions (
  id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ticker TEXT NOT NULL,
  side TEXT NOT NULL CHECK (side IN ('achat','vente')),
  quantity INT NOT NULL,
  decided_at TIMESTAMPTZ NOT NULL,
  trigger_price NUMERIC,
  snapshot JSONB NOT NULL,
  fill_date DATE,
  fill_price NUMERIC,
  fees NUMERIC,
  slippage NUMERIC
);
CREATE INDEX idx_claims_ticker ON claims(ticker);
CREATE INDEX idx_evidence_claim ON evidence(claim_id);
CREATE INDEX idx_articles_event ON news_articles(event_id);
CREATE INDEX idx_alerts_user ON alerts(user_id, status);
CREATE INDEX idx_bars_ticker ON bars(ticker, session_date);

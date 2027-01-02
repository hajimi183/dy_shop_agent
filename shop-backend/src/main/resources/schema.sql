CREATE TABLE IF NOT EXISTS events (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  source VARCHAR(32),
  type VARCHAR(64),
  payload VARCHAR(200000),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS tasks (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  type VARCHAR(64) NOT NULL,
  owner VARCHAR(64) DEFAULT '业务中台',
  payload VARCHAR(200000),
  status VARCHAR(32) DEFAULT 'queued',
  retry_count INT DEFAULT 0,
  max_retry INT DEFAULT 3,
  dedupe_key VARCHAR(255),
  error VARCHAR(2000),
  result VARCHAR(200000),
  scheduled_at VARCHAR(32),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, scheduled_at);

CREATE TABLE IF NOT EXISTS task_logs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  task_id BIGINT,
  step VARCHAR(64),
  message VARCHAR(2000),
  data VARCHAR(200000),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS external_audit (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  task_id BIGINT,
  system VARCHAR(64),
  action VARCHAR(500),
  before_data VARCHAR(200000),
  after_data VARCHAR(200000),
  verified INT DEFAULT 0,
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS rules (
  rule_key VARCHAR(128) PRIMARY KEY,
  rule_value VARCHAR(200000),
  updated_at VARCHAR(32),
  updated_by VARCHAR(64) DEFAULT 'system'
);

CREATE TABLE IF NOT EXISTS cards (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  task_id BIGINT,
  kind VARCHAR(32) DEFAULT 'manual',
  type VARCHAR(64),
  title VARCHAR(500),
  payload VARCHAR(200000),
  status VARCHAR(32) DEFAULT 'pending',
  assignee VARCHAR(64),
  resolution VARCHAR(200000),
  created_at VARCHAR(32),
  resolved_at VARCHAR(32),
  resolved_by VARCHAR(64)
);

CREATE TABLE IF NOT EXISTS approvals (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  task_id BIGINT,
  category VARCHAR(32),
  title VARCHAR(500),
  payload VARCHAR(200000),
  status VARCHAR(32) DEFAULT 'pending',
  approver VARCHAR(64),
  created_at VARCHAR(32),
  decided_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS memory (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  title VARCHAR(500),
  content VARCHAR(2000),
  tags VARCHAR(1000),
  created_by VARCHAR(64) DEFAULT 'system',
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS schedules (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(128) UNIQUE,
  event_type VARCHAR(64),
  payload VARCHAR(2000),
  mode VARCHAR(32) DEFAULT 'daily',
  interval_seconds INT DEFAULT 86400,
  at_time VARCHAR(16) DEFAULT '09:00',
  weekday INT DEFAULT 0,
  last_run VARCHAR(32),
  enabled INT DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(64) UNIQUE,
  name VARCHAR(500),
  category VARCHAR(128) DEFAULT '女装上衣',
  supplier_id BIGINT,
  cost DOUBLE DEFAULT 0,
  price DOUBLE DEFAULT 0,
  description VARCHAR(2000),
  tags VARCHAR(8000),
  prompt_notes VARCHAR(1000),
  season VARCHAR(32) DEFAULT '春夏',
  status VARCHAR(32) DEFAULT 'draft',
  video_url VARCHAR(1000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS product_assets (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT,
  kind VARCHAR(32),
  url VARCHAR(1000),
  requirement VARCHAR(1000)
);

CREATE TABLE IF NOT EXISTS models (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(128),
  pose VARCHAR(64),
  scene VARCHAR(64),
  body VARCHAR(64),
  tags VARCHAR(2000),
  image_url VARCHAR(1000),
  active INT DEFAULT 1
);

CREATE TABLE IF NOT EXISTS vocab (
  dimension VARCHAR(64) PRIMARY KEY,
  words VARCHAR(4000)
);

CREATE TABLE IF NOT EXISTS outfits (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT,
  model_id BIGINT,
  score DOUBLE DEFAULT 0,
  reason VARCHAR(1000),
  metrics VARCHAR(8000),
  status VARCHAR(32) DEFAULT 'proposed',
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS generations (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT,
  model_id BIGINT,
  outfit_id BIGINT,
  image_kind VARCHAR(32),
  model_name VARCHAR(64),
  prompt VARCHAR(4000),
  attempt INT DEFAULT 1,
  status VARCHAR(32) DEFAULT 'pending',
  reject_reason VARCHAR(500),
  url VARCHAR(1000),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS suppliers (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(255),
  factory_tag VARCHAR(32) DEFAULT '贸易商',
  star DOUBLE DEFAULT 4.5,
  repurchase_rate DOUBLE DEFAULT 0.3,
  years INT DEFAULT 2,
  platform_code VARCHAR(64),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS supplier_products (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  supplier_id BIGINT,
  name VARCHAR(255),
  cost DOUBLE DEFAULT 0,
  platform_code VARCHAR(64),
  raw VARCHAR(4000),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS source_items (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  supplier_id BIGINT,
  source_url VARCHAR(500),
  raw VARCHAR(8000),
  cleaned VARCHAR(8000),
  mapped VARCHAR(8000),
  capture_method VARCHAR(32),
  status VARCHAR(32) DEFAULT 'collected',
  note VARCHAR(1000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS title_terms (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  term VARCHAR(128),
  popularity INT DEFAULT 0,
  conversion DOUBLE DEFAULT 0,
  competition DOUBLE DEFAULT 1,
  week VARCHAR(32),
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS titles (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT,
  title VARCHAR(500),
  main_terms VARCHAR(2000),
  explain VARCHAR(8000),
  active INT DEFAULT 1,
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS sales_daily (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sale_date VARCHAR(32),
  platform VARCHAR(64),
  shop VARCHAR(128),
  operator VARCHAR(64),
  product_code VARCHAR(64),
  sales_qty INT DEFAULT 0,
  sales_amount DOUBLE DEFAULT 0,
  return_qty INT DEFAULT 0,
  refund_amount DOUBLE DEFAULT 0,
  ad_spend DOUBLE DEFAULT 0,
  cost DOUBLE DEFAULT 0,
  conversion_rate DOUBLE DEFAULT 0
);

CREATE TABLE IF NOT EXISTS report_daily (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sale_date VARCHAR(32),
  product_code VARCHAR(64),
  shops VARCHAR(2000),
  sales_qty INT DEFAULT 0,
  sales_amount DOUBLE DEFAULT 0,
  return_qty INT DEFAULT 0,
  refund_amount DOUBLE DEFAULT 0,
  ad_spend DOUBLE DEFAULT 0,
  cost DOUBLE DEFAULT 0,
  net_sales DOUBLE DEFAULT 0,
  return_rate DOUBLE DEFAULT 0,
  ad_ratio DOUBLE DEFAULT 0,
  gross_profit DOUBLE DEFAULT 0,
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS mapping_tables (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  platform VARCHAR(64),
  category VARCHAR(128),
  fields VARCHAR(20000),
  CONSTRAINT uk_mapping UNIQUE (platform, category)
);

CREATE TABLE IF NOT EXISTS listing_sheets (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sheet_no VARCHAR(64) UNIQUE,
  product_id BIGINT,
  shops VARCHAR(4000),
  price DOUBLE DEFAULT 0,
  colors VARCHAR(2000),
  sizes VARCHAR(2000),
  title VARCHAR(500),
  images VARCHAR(8000),
  status VARCHAR(32) DEFAULT 'draft',
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS listings (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sheet_id BIGINT,
  platform VARCHAR(64),
  shop VARCHAR(128),
  platform_item_code VARCHAR(128),
  status VARCHAR(32) DEFAULT 'created',
  payload VARCHAR(20000),
  verify_data VARCHAR(20000),
  price_check VARCHAR(8000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS orders (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  order_no VARCHAR(64) UNIQUE,
  platform VARCHAR(64),
  shop VARCHAR(128),
  items VARCHAR(8000),
  buyer_note VARCHAR(1000),
  refund_flag INT DEFAULT 0,
  address_changed INT DEFAULT 0,
  status VARCHAR(32) DEFAULT 'new',
  decision VARCHAR(64) DEFAULT '',
  detail VARCHAR(20000),
  human_touched INT DEFAULT 0,
  expected_arrival VARCHAR(32),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS inventory (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sku VARCHAR(128) UNIQUE,
  product_code VARCHAR(64),
  color VARCHAR(64),
  size VARCHAR(32),
  warehouse_qty INT DEFAULT 0,
  defective INT DEFAULT 0,
  supplier_id BIGINT,
  supplier_sku VARCHAR(128),
  in_transit INT DEFAULT 0,
  in_transit_eta VARCHAR(32),
  last_sale_date VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS purchase_suggestions (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sku VARCHAR(128),
  product_code VARCHAR(64),
  qty INT,
  status_tag VARCHAR(32) DEFAULT '备货',
  supplier_id BIGINT,
  reason VARCHAR(1000),
  status VARCHAR(32) DEFAULT 'proposed',
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  po_no VARCHAR(64) UNIQUE,
  supplier_id BIGINT,
  items VARCHAR(8000),
  total_cost DOUBLE DEFAULT 0,
  status VARCHAR(32) DEFAULT 'created',
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS return_batches (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  batch_no VARCHAR(64) UNIQUE,
  status VARCHAR(32) DEFAULT 'proposed',
  created_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS return_items (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  batch_id BIGINT,
  sku VARCHAR(128),
  product_code VARCHAR(64),
  supplier_id BIGINT,
  purchase_order_id BIGINT,
  reason VARCHAR(500),
  qty INT DEFAULT 0,
  status VARCHAR(32) DEFAULT 'proposed',
  tracking_no VARCHAR(128),
  return_address VARCHAR(500),
  refund_status VARCHAR(32),
  note VARCHAR(1000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS find_jobs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  task_no VARCHAR(64),
  image_url VARCHAR(1000),
  mode VARCHAR(32),
  status VARCHAR(32) DEFAULT 'pending',
  request VARCHAR(8000),
  response VARCHAR(100000),
  error VARCHAR(1000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS videos (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  product_id BIGINT,
  images VARCHAR(8000),
  prompt VARCHAR(4000),
  action VARCHAR(255),
  action_type VARCHAR(32),
  model VARCHAR(32),
  provider VARCHAR(32),
  status VARCHAR(32) DEFAULT 'queued',
  url VARCHAR(1000),
  error VARCHAR(1000),
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS dev_tickets (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  ticket_no VARCHAR(64) UNIQUE,
  source VARCHAR(64) DEFAULT '需求',
  title VARCHAR(500),
  description VARCHAR(4000),
  status VARCHAR(32) DEFAULT 'intake',
  plan VARCHAR(4000),
  diff VARCHAR(8000),
  test_result VARCHAR(2000),
  small_change INT DEFAULT 0,
  created_at VARCHAR(32),
  updated_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS employees (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(128),
  role VARCHAR(64) DEFAULT '运营',
  whitelist_shops VARCHAR(2000),
  spend_limit DOUBLE DEFAULT 500,
  enabled INT DEFAULT 1
);

CREATE TABLE IF NOT EXISTS shifts (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  employee_id BIGINT,
  shift_no INT,
  status VARCHAR(32) DEFAULT 'running',
  plan VARCHAR(8000),
  work_log VARCHAR(20000),
  handoff_log VARCHAR(4000),
  started_at VARCHAR(32),
  ended_at VARCHAR(32)
);

CREATE TABLE IF NOT EXISTS adapter_state (
  state_key VARCHAR(128) PRIMARY KEY,
  state_value VARCHAR(200000)
);

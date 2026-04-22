PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS organizations (
  id TEXT PRIMARY KEY,
  org_type TEXT NOT NULL CHECK (org_type IN ('fan_club', 'mcn', 'agency')),
  name TEXT NOT NULL,
  contact_name TEXT,
  contact_email TEXT,
  market TEXT NOT NULL DEFAULT 'JP',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS briefs (
  id TEXT PRIMARY KEY,
  organization_id TEXT NOT NULL,
  title TEXT NOT NULL,
  raw_requirement TEXT NOT NULL,
  target_star TEXT,
  campaign_scene TEXT,
  budget_min REAL,
  budget_max REAL,
  deadline_date TEXT,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'parsed', 'planned', 'approved', 'rejected')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (organization_id) REFERENCES organizations(id)
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id TEXT PRIMARY KEY,
  brief_id TEXT NOT NULL,
  request_id TEXT,
  agent_type TEXT NOT NULL CHECK (agent_type IN ('brief_parser', 'design_planner', 'workorder_builder', 'support_assistant')),
  input_json TEXT NOT NULL,
  output_json TEXT,
  run_status TEXT NOT NULL CHECK (run_status IN ('queued', 'running', 'success', 'failed')),
  error_message TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (brief_id) REFERENCES briefs(id)
);

CREATE TABLE IF NOT EXISTS design_assets (
  id TEXT PRIMARY KEY,
  brief_id TEXT NOT NULL,
  asset_type TEXT NOT NULL CHECK (asset_type IN ('image_mockup', 'copy', 'style_guide')),
  source TEXT NOT NULL CHECK (source IN ('local_aigc', 'manual')),
  file_path TEXT,
  content_text TEXT,
  qc_status TEXT NOT NULL DEFAULT 'pending' CHECK (qc_status IN ('pending', 'pass', 'warn', 'fail')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (brief_id) REFERENCES briefs(id)
);

CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY,
  brief_id TEXT NOT NULL,
  order_no TEXT UNIQUE NOT NULL,
  currency TEXT NOT NULL DEFAULT 'JPY',
  amount_total REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed', 'in_production', 'shipped', 'delivered', 'cancelled')),
  recipient_name TEXT,
  shipping_country TEXT DEFAULT 'JP',
  shipping_address TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (brief_id) REFERENCES briefs(id)
);

CREATE TABLE IF NOT EXISTS order_items (
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  sku_code TEXT NOT NULL,
  product_name TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_price REAL NOT NULL DEFAULT 0,
  spec_json TEXT,
  design_asset_id TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (order_id) REFERENCES orders(id),
  FOREIGN KEY (design_asset_id) REFERENCES design_assets(id)
);

CREATE TABLE IF NOT EXISTS production_workorders (
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  factory_name TEXT NOT NULL DEFAULT 'mock_factory',
  print_file_path TEXT,
  metadata_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'accepted', 'in_progress', 'completed', 'failed')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (order_id) REFERENCES orders(id)
);

CREATE TABLE IF NOT EXISTS shipment_events (
  id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  tracking_no TEXT,
  carrier TEXT DEFAULT 'mock_carrier',
  event_type TEXT NOT NULL CHECK (event_type IN ('picked', 'linehaul', 'arrived', 'delivered')),
  event_time TEXT NOT NULL,
  location TEXT,
  remark TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  FOREIGN KEY (order_id) REFERENCES orders(id)
);

CREATE TABLE IF NOT EXISTS support_tickets (
  id TEXT PRIMARY KEY,
  request_id TEXT,
  order_id TEXT,
  organization_id TEXT,
  question TEXT NOT NULL,
  answer TEXT,
  answer_source TEXT NOT NULL DEFAULT 'agent' CHECK (answer_source IN ('agent', 'manual')),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  resolved_at TEXT,
  FOREIGN KEY (order_id) REFERENCES orders(id),
  FOREIGN KEY (organization_id) REFERENCES organizations(id)
);

CREATE INDEX IF NOT EXISTS idx_briefs_org ON briefs(organization_id);
CREATE INDEX IF NOT EXISTS idx_orders_brief ON orders(brief_id);
CREATE INDEX IF NOT EXISTS idx_workorders_order ON production_workorders(order_id);
CREATE INDEX IF NOT EXISTS idx_shipments_order ON shipment_events(order_id);


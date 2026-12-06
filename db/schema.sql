-- ==========================================
-- A. SYNTHETIC BUSINESS DATA (APEX RETAIL CORP)
-- ==========================================

CREATE TABLE IF NOT EXISTS sales_orders (
    order_id SERIAL PRIMARY KEY,
    order_date DATE NOT NULL,
    region VARCHAR(50) NOT NULL,          -- 'North', 'South', 'East', 'West'
    category VARCHAR(50) NOT NULL,        -- 'Electronics', 'Furniture', 'Apparel', 'Home', 'Sports'
    product_name VARCHAR(100) NOT NULL,
    units_sold INT NOT NULL,
    revenue NUMERIC(12, 2) NOT NULL,
    profit NUMERIC(12, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_stock (
    sku_id SERIAL PRIMARY KEY,
    warehouse VARCHAR(50) NOT NULL,       -- 'WH-Alpha', 'WH-Beta', 'WH-Gamma'
    category VARCHAR(50) NOT NULL,
    product_name VARCHAR(100) NOT NULL,
    stock_level INT NOT NULL,
    reorder_point INT NOT NULL,
    unit_cost NUMERIC(10, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS support_tickets (
    ticket_id SERIAL PRIMARY KEY,
    created_date DATE NOT NULL,
    department VARCHAR(50) NOT NULL,      -- 'Billing', 'Technical', 'Shipping', 'Returns'
    priority VARCHAR(20) NOT NULL,        -- 'Low', 'Medium', 'High', 'Critical'
    resolution_hours NUMERIC(6, 2) NOT NULL,
    csat_score INT NOT NULL               -- 1 to 5
);

-- ==========================================
-- B. VISUAL TASK FACTORY CORE TABLES
-- ==========================================

CREATE TABLE IF NOT EXISTS visual_tasks (
    task_id SERIAL PRIMARY KEY,
    domain VARCHAR(50) NOT NULL,          -- 'sales', 'inventory', 'support'
    chart_type VARCHAR(50) NOT NULL,      -- 'bar', 'pie', 'line', 'grouped_bar'
    difficulty VARCHAR(20) NOT NULL,      -- 'easy', 'medium', 'hard'
    image_path TEXT NOT NULL,             -- Relative path: 'dataset/images/sales_bar_easy_001.png'
    question TEXT NOT NULL,               -- Must end with strict JSON instruction
    ground_truth TEXT NOT NULL,           -- Deterministic answer stored as string
    verifier_type VARCHAR(20) NOT NULL,   -- 'exact' | 'numeric' | 'boolean'
    tolerance NUMERIC(5, 4) DEFAULT 0.02, -- 2% default tolerance for numeric answers
    metadata_json JSONB NOT NULL,         -- {"labels": [...], "values": [...], "sql_query": "...", "seed": 42}
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS model_evaluations (
    eval_id SERIAL PRIMARY KEY,
    task_id INT NOT NULL REFERENCES visual_tasks(task_id) ON DELETE CASCADE,
    model_name VARCHAR(100) NOT NULL,     -- e.g., 'gemini-2.5-flash', 'llama-3.2-11b-vision-preview'
    provider VARCHAR(50) NOT NULL,        -- 'google', 'groq', 'openrouter'
    raw_response TEXT,                    -- Unmodified raw string returned by VLM
    parsed_answer TEXT,                   -- Extracted value from JSON {"answer": ...}
    is_correct BOOLEAN,                   -- NULL until verified by Person 3
    error_type VARCHAR(50),               -- 'none' | 'parse_failure' | 'wrong_answer' | 'type_mismatch' | 'api_error'
    latency_ms INT,                       -- API round-trip time in milliseconds
    evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(task_id, model_name)
);

-- Interactive Playground data is kept separate from the benchmark leaderboard.
CREATE TABLE IF NOT EXISTS manual_cases (
    case_id BIGSERIAL PRIMARY KEY,
    source_task_id INT REFERENCES visual_tasks(task_id) ON DELETE SET NULL,
    image_name TEXT NOT NULL,
    image_mime_type VARCHAR(100) NOT NULL DEFAULT 'image/png',
    image_data BYTEA NOT NULL,
    question TEXT NOT NULL,
    expected_answer TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE manual_cases
    ADD COLUMN IF NOT EXISTS source_task_id INT REFERENCES visual_tasks(task_id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS manual_runs (
    run_id BIGSERIAL PRIMARY KEY,
    case_id BIGINT NOT NULL REFERENCES manual_cases(case_id) ON DELETE CASCADE,
    model_name VARCHAR(150) NOT NULL,
    provider VARCHAR(50) NOT NULL,
    raw_response TEXT,
    latency_ms INT,
    error TEXT,
    review_status VARCHAR(20) NOT NULL DEFAULT 'needs_review'
        CHECK (review_status IN ('correct', 'incorrect', 'needs_review', 'error')),
    reviewed_answer TEXT,
    review_notes TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMP
);

-- Indexes for fast dashboard queries
CREATE INDEX IF NOT EXISTS idx_tasks_domain_diff ON visual_tasks(domain, difficulty);
CREATE INDEX IF NOT EXISTS idx_evals_model ON model_evaluations(model_name);
CREATE INDEX IF NOT EXISTS idx_evals_task ON model_evaluations(task_id);
CREATE INDEX IF NOT EXISTS idx_manual_runs_case ON manual_runs(case_id);
CREATE INDEX IF NOT EXISTS idx_manual_cases_created ON manual_cases(created_at DESC);

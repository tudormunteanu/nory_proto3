-- Subset of the full Nory schema: 24 tables covering junction joins,
-- conditional relationships, soft-delete filtering, multi-hop paths,
-- inventory insights (period reports, waste items, daily reports),
-- waste logs (stock waste events), units of measure, and hourly sales roll-up per branch.

CREATE TABLE units (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    symbol VARCHAR(20) NOT NULL
);

CREATE TABLE brands (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL
);

CREATE TABLE branches (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    address TEXT NOT NULL,
    email_address VARCHAR(255) NOT NULL,
    brand_id VARCHAR(36) NOT NULL,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

CREATE TABLE suppliers (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    brand_id VARCHAR(36) NOT NULL,
    purchase_order_email_address VARCHAR(255) NOT NULL,
    currency VARCHAR(10) NOT NULL,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

CREATE TABLE supplier_branches (
    supplier_id VARCHAR(36) NOT NULL,
    branch_id VARCHAR(36) NOT NULL,
    PRIMARY KEY (supplier_id, branch_id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id),
    FOREIGN KEY (branch_id) REFERENCES branches(id)
);

CREATE TABLE brand_items (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    brand_id VARCHAR(36) NOT NULL,
    brand_item_type VARCHAR(20) NOT NULL CHECK (brand_item_type IN ('food', 'beverage', 'other')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    category_name VARCHAR(255),
    item_type VARCHAR(50) NOT NULL CHECK (item_type IN ('supplied_item', 'batch_item')),
    created TIMESTAMP,
    modified TIMESTAMP,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

CREATE TABLE brand_item_branches (
    brand_item_id VARCHAR(36) NOT NULL,
    branch_id VARCHAR(36) NOT NULL,
    PRIMARY KEY (brand_item_id, branch_id),
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id),
    FOREIGN KEY (branch_id) REFERENCES branches(id)
);

CREATE TABLE brand_item_units (
    brand_item_id VARCHAR(36) NOT NULL,
    unit_id VARCHAR(36) NOT NULL,
    PRIMARY KEY (brand_item_id, unit_id),
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id),
    FOREIGN KEY (unit_id) REFERENCES units(id)
);

CREATE TABLE brand_item_purchasing_info (
    id VARCHAR(36) PRIMARY KEY,
    brand_item_id VARCHAR(36) NOT NULL,
    supplier_id VARCHAR(36) NOT NULL,
    unit JSON NOT NULL,
    price DECIMAL(10, 4) NOT NULL,
    price_including_tax DECIMAL(10, 4) NOT NULL,
    currency VARCHAR(20) NOT NULL,
    tax_percentage DECIMAL(5, 2) NOT NULL DEFAULT 0,
    supplier_code VARCHAR(100),
    supplier_name VARCHAR(255),
    min_order_quantity DECIMAL(10, 4),
    is_main_purchasing_order_info BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
);

CREATE TABLE batch_recipes (
    brand_item_id VARCHAR(36) PRIMARY KEY,
    recipe_name VARCHAR(255),
    yield_size DECIMAL(10, 4) NOT NULL,
    yield_unit_of_measure VARCHAR(50) NOT NULL,
    prep_time INTEGER,
    shelf_life INTEGER,
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id)
);

CREATE TABLE batch_recipe_ingredients (
    id VARCHAR(36) PRIMARY KEY,
    batch_recipe_id VARCHAR(36) NOT NULL,
    ingredient_brand_item_id VARCHAR(36) NOT NULL,
    quantity DECIMAL(10, 4) NOT NULL,
    unit_of_measure VARCHAR(50) NOT NULL,
    FOREIGN KEY (batch_recipe_id) REFERENCES batch_recipes(brand_item_id),
    FOREIGN KEY (ingredient_brand_item_id) REFERENCES brand_items(id)
);

CREATE TABLE menu_items (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    brand_id VARCHAR(36) NOT NULL,
    target_sale_price DECIMAL(10, 2) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('active', 'inactive')),
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

CREATE TABLE menu_item_branches (
    menu_item_id VARCHAR(36) NOT NULL,
    branch_id VARCHAR(36) NOT NULL,
    PRIMARY KEY (menu_item_id, branch_id),
    FOREIGN KEY (menu_item_id) REFERENCES menu_items(id),
    FOREIGN KEY (branch_id) REFERENCES branches(id)
);

CREATE TABLE menu_ingredients (
    id VARCHAR(36) PRIMARY KEY,
    menu_item_id VARCHAR(36) NOT NULL,
    brand_item_id VARCHAR(36) NOT NULL,
    quantity DECIMAL(10, 4) NOT NULL,
    unit_of_measure VARCHAR(50),
    FOREIGN KEY (menu_item_id) REFERENCES menu_items(id),
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id)
);

CREATE TABLE inventory_insights (
    id VARCHAR(36) PRIMARY KEY,
    created TIMESTAMP,
    modified TIMESTAMP,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    start_date TIMESTAMP NOT NULL,
    end_date TIMESTAMP NOT NULL,
    opening_count_id VARCHAR(36),
    closing_count_id VARCHAR(36),
    brand_id VARCHAR(36) NOT NULL,
    branch_id VARCHAR(36) NOT NULL,
    version VARCHAR(20),
    is_period_locked BOOLEAN,
    sales DECIMAL(12, 2),
    total_assigned_sales DECIMAL(12, 2),
    cost_of_sales_total DECIMAL(12, 2),
    cost_of_sales_food DECIMAL(12, 2),
    cost_of_sales_beverage DECIMAL(12, 2),
    cost_of_sales_miscellaneous DECIMAL(12, 2),
    theoretical_cos_total DECIMAL(12, 2),
    theoretical_cos_food DECIMAL(12, 2),
    theoretical_cos_beverage DECIMAL(12, 2),
    theoretical_cos_miscellaneous DECIMAL(12, 2),
    gp_actual_total DECIMAL(12, 2),
    gp_actual_food DECIMAL(12, 2),
    gp_actual_beverage DECIMAL(12, 2),
    gp_actual_miscellaneous DECIMAL(12, 2),
    gp_theoretical_total DECIMAL(12, 2),
    gp_theoretical_food DECIMAL(12, 2),
    gp_theoretical_beverage DECIMAL(12, 2),
    gp_theoretical_miscellaneous DECIMAL(12, 2),
    waste_total DECIMAL(12, 2),
    waste_accounted_total DECIMAL(12, 2),
    waste_accounted_food DECIMAL(12, 2),
    waste_accounted_beverage DECIMAL(12, 2),
    waste_accounted_miscellaneous DECIMAL(12, 2),
    waste_unaccounted_total DECIMAL(12, 2),
    waste_unaccounted_food DECIMAL(12, 2),
    waste_unaccounted_beverage DECIMAL(12, 2),
    waste_unaccounted_miscellaneous DECIMAL(12, 2),
    variance_total DECIMAL(12, 2),
    gp_variance_total DECIMAL(12, 2),
    cogs_variance_total DECIMAL(12, 2),
    variance_accounted_waste DECIMAL(12, 2),
    variance_unaccounted_waste DECIMAL(12, 2),
    variance_unaccounted_surplus DECIMAL(12, 2),
    surplus_food DECIMAL(12, 2),
    surplus_beverage DECIMAL(12, 2),
    surplus_miscellaneous DECIMAL(12, 2),
    sales_food DECIMAL(12, 2),
    sales_beverage DECIMAL(12, 2),
    sales_miscellaneous DECIMAL(12, 2),
    health_issues JSON,
    business_recommendations JSON,
    using_consistent_variance BOOLEAN,
    FOREIGN KEY (brand_id) REFERENCES brands(id),
    FOREIGN KEY (branch_id) REFERENCES branches(id)
);

CREATE TABLE inventory_insight_waste_items (
    id VARCHAR(36) PRIMARY KEY,
    inventory_insight_id VARCHAR(36) NOT NULL,
    name VARCHAR(255) NOT NULL,
    quantity DECIMAL(12, 4) NOT NULL,
    display_quantity DECIMAL(12, 4),
    value DECIMAL(12, 4) NOT NULL,
    reason VARCHAR(100) NOT NULL,
    display_unit JSON,
    FOREIGN KEY (inventory_insight_id) REFERENCES inventory_insights(id)
);

CREATE TABLE inventory_insight_daily_reports (
    id VARCHAR(36) PRIMARY KEY,
    inventory_insight_id VARCHAR(36) NOT NULL,
    report_date DATE NOT NULL,
    sales DECIMAL(12, 2),
    accounted_waste_total DECIMAL(12, 2),
    accounted_waste_food DECIMAL(12, 2),
    accounted_waste_beverage DECIMAL(12, 2),
    accounted_waste_miscellaneous DECIMAL(12, 2),
    unaccounted_waste_total DECIMAL(12, 2),
    unaccounted_waste_food DECIMAL(12, 2),
    unaccounted_waste_beverage DECIMAL(12, 2),
    unaccounted_waste_miscellaneous DECIMAL(12, 2),
    FOREIGN KEY (inventory_insight_id) REFERENCES inventory_insights(id)
);

-- Scope: Individual waste logging events recorded by staff
CREATE TABLE waste_logs (
    id VARCHAR(36) PRIMARY KEY,
    created TIMESTAMP,
    modified TIMESTAMP,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    stock_action_type VARCHAR(50) NOT NULL,
    stock_action_cls VARCHAR(50),
    brand_id VARCHAR(36) NOT NULL,
    branch_ids JSON,
    external_brand_id VARCHAR(36),
    external_branch_ids JSON,
    logged_by_id VARCHAR(36),
    logged_by_name VARCHAR(255),
    logged_by_profile_picture TEXT,
    is_stock_locked BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (brand_id) REFERENCES brands(id)
);

-- Scope: Individual brand items wasted in a waste log
CREATE TABLE waste_log_items (
    id VARCHAR(36) PRIMARY KEY,
    waste_log_id VARCHAR(36) NOT NULL,
    brand_item_id VARCHAR(36) NOT NULL,
    waste_reason VARCHAR(100),
    is_should_have BOOLEAN,
    item_cls VARCHAR(50),
    FOREIGN KEY (waste_log_id) REFERENCES waste_logs(id),
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id)
);

-- Scope: Unit-level quantities for each wasted item
CREATE TABLE waste_log_item_unit_counts (
    id VARCHAR(36) PRIMARY KEY,
    waste_log_item_id VARCHAR(36) NOT NULL,
    unit_type VARCHAR(20) NOT NULL,
    unit_cls VARCHAR(50),
    unit_of_measure VARCHAR(50),
    unit_label VARCHAR(100),
    package_size DECIMAL(10, 4),
    packages_per_case INTEGER,
    is_used_in_counts BOOLEAN,
    quantity DECIMAL(12, 4),
    invoice_quantity DECIMAL(12, 4),
    invoice_price_per_unit DECIMAL(10, 4),
    invoice_currency VARCHAR(10),
    count_cls VARCHAR(50),
    FOREIGN KEY (waste_log_item_id) REFERENCES waste_log_items(id)
);

-- Scope: Menu items wasted (prepared food waste)
CREATE TABLE waste_log_menu_item_counts (
    id VARCHAR(36) PRIMARY KEY,
    waste_log_id VARCHAR(36) NOT NULL,
    menu_item_id VARCHAR(36),
    unit_counts JSON,
    waste_reason VARCHAR(100),
    FOREIGN KEY (waste_log_id) REFERENCES waste_logs(id),
    FOREIGN KEY (menu_item_id) REFERENCES menu_items(id)
);

-- Scope: Brand items wasted as part of menu item preparation waste
CREATE TABLE waste_log_menu_brand_item_counts (
    id VARCHAR(36) PRIMARY KEY,
    waste_log_id VARCHAR(36) NOT NULL,
    brand_item_id VARCHAR(36),
    menu_item_id VARCHAR(36),
    unit_counts JSON,
    waste_reason VARCHAR(100),
    FOREIGN KEY (waste_log_id) REFERENCES waste_logs(id),
    FOREIGN KEY (brand_item_id) REFERENCES brand_items(id),
    FOREIGN KEY (menu_item_id) REFERENCES menu_items(id)
);

-- Scope: Itemized order details linked to menu items (for sales attribution)
CREATE TABLE order_items_to_menu_items (
    order_item_id BIGINT,
    order_id BIGINT,
    order_item_order_id BIGINT,
    order_item_external_product_id VARCHAR(255),
    pos_item_pos_id VARCHAR(255),
    order_item_external_product_name VARCHAR(255),
    pos_item_name VARCHAR(255),
    menu_item_name VARCHAR(255),
    menu_item_id VARCHAR(36),
    order_item_price BIGINT,
    order_item_amount BIGINT,
    order_created_at TIMESTAMP,
    order_status VARCHAR(50),
    order_total BIGINT,
    order_tips BIGINT,
    order_service_charge BIGINT,
    brand_id VARCHAR(36),
    branch_id VARCHAR(36)
);

-- Scope: Hourly sales roll-up per branch
CREATE TABLE sales_hourly (
    id BIGINT PRIMARY KEY,
    hour TIMESTAMP NOT NULL,
    tips BIGINT,
    branch_id VARCHAR(36) NOT NULL,
    sales_total BIGINT,
    orders_total BIGINT,
    sales_dine_in BIGINT,
    sales_pick_up BIGINT,
    orders_dine_in BIGINT,
    orders_pick_up BIGINT,
    sales_delivery BIGINT,
    service_charge BIGINT,
    mean_dwell_time VARCHAR(255),
    orders_delivery BIGINT,
    mean_cheque_size BIGINT,
    mean_cheque_size_dine_in BIGINT,
    mean_cheque_size_pick_up BIGINT,
    mean_cheque_size_delivery BIGINT,
    FOREIGN KEY (branch_id) REFERENCES branches(id)
);

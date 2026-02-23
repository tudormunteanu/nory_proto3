import json
import logging
import re
import uuid
from datetime import date, timedelta
from pathlib import Path

import duckdb

from .config import DATA_DIR, PROTO_DIR

logger = logging.getLogger(__name__)

BRAND_EXPORTS_DIR = DATA_DIR / "exports" / "mad egg"
LATEST_DATE = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")


def _load_json(filename: str) -> dict | list:
    filepath = BRAND_EXPORTS_DIR / LATEST_DATE / filename
    with open(filepath) as f:
        return json.load(f)


def _get_available_branches() -> list[str]:
    date_dir = BRAND_EXPORTS_DIR / LATEST_DATE
    if not date_dir.exists():
        return []
    return [d.name for d in date_dir.iterdir() if d.is_dir() and d.name != "all"]


def _load_branch_json(branch_name: str, subpath: str) -> dict | list:
    filepath = BRAND_EXPORTS_DIR / LATEST_DATE / branch_name / subpath
    with open(filepath) as f:
        return json.load(f)


def _preprocess_ddl(raw_sql: str) -> str:
    sql = re.sub(r"--[^\n]*", "", raw_sql)
    sql = re.sub(
        r",?\s*FOREIGN KEY\s*\([^)]*\)\s*REFERENCES\s*\w+\s*\([^)]*\)", "", sql
    )
    sql = re.sub(r"\s*CHECK\s*\((?:[^()]*\([^()]*\))*[^()]*\)", "", sql)
    sql = re.sub(r"\bNOT NULL\b", "", sql)
    sql = re.sub(r",\s*\)", "\n)", sql)
    return sql


class Database:
    def __init__(self, *, populate: bool = True):
        self.conn = duckdb.connect(
            Path(__file__).parent.parent.parent / "data" / "db" / "prototype3.duckdb"
        )
        if populate:
            self._create_tables()
            self._seed()
            logger.info("Database ready (%d tables)", self._table_count())
        else:
            logger.info("Database ready (existing schema and data, no setup)")

    def execute(self, sql: str, params: list | None = None):
        if params:
            return self.conn.execute(sql, params)
        return self.conn.execute(sql)

    def query(self, sql: str, params: list | None = None) -> list[dict]:
        result = self.execute(sql, params)
        cols = [d[0] for d in result.description]
        return [dict(zip(cols, row)) for row in result.fetchall()]

    def describe_tables(self) -> dict[str, list[dict]]:
        tables = {}
        for (name,) in self.conn.execute("SHOW TABLES").fetchall():
            rows = self.query(f"DESCRIBE {name}")
            tables[name] = [
                {"column": r["column_name"], "type": r["column_type"]} for r in rows
            ]
        return tables

    def _table_count(self) -> int:
        return self.conn.execute(
            "SELECT count(*) FROM information_schema.tables"
        ).fetchone()[0]

    def _create_tables(self):
        ddl_path = PROTO_DIR / ".." / "data" / "schema.sql"
        raw = ddl_path.read_text()
        for stmt in _preprocess_ddl(raw).split(";"):
            stmt = stmt.strip()
            if stmt:
                try:
                    self.conn.execute(stmt)
                except Exception as e:
                    logger.debug("DDL skip: %s", e)

        for table, col, defn in [
            ("branches", "is_deleted", "BOOLEAN DEFAULT FALSE"),
            ("suppliers", "is_deleted", "BOOLEAN DEFAULT FALSE"),
            ("menu_items", "is_deleted", "BOOLEAN DEFAULT FALSE"),
        ]:
            try:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {defn}")
            except Exception:
                pass

    def _seed(self):
        branches_data = _load_json("all/inventory/branches.json")
        branches = branches_data.get("branches", branches_data)
        brand_items = _load_json("all/inventory/brand_items.json")
        menu_items = _load_json("all/inventory/menu_items.json")
        suppliers_data = _load_json("all/inventory/suppliers.json")
        suppliers = suppliers_data.get("suppliers", suppliers_data)

        self._seed_units()
        self._seed_brands(branches, brand_items, suppliers)
        self._seed_branches(branches)
        self._seed_suppliers(suppliers)
        self._seed_supplier_branches(suppliers)
        self._seed_brand_items(brand_items)
        self._seed_brand_item_branches(brand_items)
        self._seed_brand_item_units(brand_items)
        self._seed_purchasing_info(brand_items)
        self._seed_batch_recipes(brand_items)
        self._seed_batch_recipe_ingredients(brand_items)
        self._seed_menu_items(menu_items)
        self._seed_menu_item_branches(menu_items)
        self._seed_menu_ingredients(menu_items)
        self._seed_inventory_insights()
        self._seed_inventory_insight_waste_items()
        self._seed_inventory_insight_daily_reports()
        self._seed_waste_logs()
        self._seed_purchase_orders()
        self._seed_order_items_to_menu_items()
        self._seed_sales_hourly()
        self._seed_sales_forecast()

    def _seed_units(self):
        """Seed common units of measure. Uses unit_of_measure string as id."""
        common = [
            ("each", "Each", "ea"),
            ("kilogram", "Kilogram", "kg"),
            ("gram", "Gram", "g"),
            ("litre", "Litre", "l"),
            ("millilitre", "Millilitre", "ml"),
        ]
        for uid, name, symbol in common:
            try:
                self.conn.execute(
                    "INSERT INTO units (id, name, symbol) VALUES (?, ?, ?)",
                    [uid, name, symbol],
                )
            except Exception:
                pass

    def _seed_brand_item_units(self, items):
        """Extract unit links from brand_items.units JSON. Uses unit_of_measure as unit_id."""
        for i in items:
            for u in i.get("units", []):
                body = u.get("unit_body", {})
                unit_id = body.get("unit_of_measure", "each")
                try:
                    self.conn.execute(
                        "INSERT INTO units (id, name, symbol) VALUES (?, ?, ?)",
                        [
                            unit_id,
                            unit_id.capitalize(),
                            unit_id[:2] if len(unit_id) >= 2 else unit_id,
                        ],
                    )
                except Exception:
                    pass
                try:
                    self.conn.execute(
                        "INSERT INTO brand_item_units (brand_item_id, unit_id) VALUES (?, ?)",
                        [i["id"], unit_id],
                    )
                except Exception:
                    pass

    def _seed_brands(self, branches, brand_items, suppliers):
        ids = set()
        for src in (branches, brand_items, suppliers):
            for row in src:
                if "brand" in row:
                    ids.add(row["brand"])
        for bid in ids:
            self.conn.execute(
                "INSERT INTO brands (id, name) VALUES (?, ?)", [bid, "Mad Egg"]
            )

    def _seed_branches(self, branches):
        for b in branches:
            self.conn.execute(
                "INSERT INTO branches (id, name, address, email_address, brand_id, is_deleted) VALUES (?,?,?,?,?,?)",
                [
                    b["id"],
                    b["name"],
                    b.get("address", ""),
                    b.get("email_address", ""),
                    b.get("brand", ""),
                    b.get("is_deleted", False),
                ],
            )

    def _seed_suppliers(self, suppliers):
        for s in suppliers:
            self.conn.execute(
                "INSERT INTO suppliers (id, name, brand_id, purchase_order_email_address, currency, is_deleted) VALUES (?,?,?,?,?,?)",
                [
                    s["id"],
                    s["name"],
                    s.get("brand", ""),
                    s.get("purchase_order_email_address", ""),
                    s.get("currency", "EUR"),
                    s.get("is_deleted", False),
                ],
            )

    def _seed_supplier_branches(self, suppliers):
        for s in suppliers:
            for bid in s.get("branches", []):
                try:
                    self.conn.execute(
                        "INSERT INTO supplier_branches VALUES (?,?)", [s["id"], bid]
                    )
                except Exception:
                    pass

    def _seed_brand_items(self, items):
        for i in items:
            self.conn.execute(
                "INSERT INTO brand_items (id,name,brand_id,brand_item_type,is_active,is_deleted,category_name,item_type,created,modified) VALUES (?,?,?,?,?,?,?,?,?,?)",
                [
                    i["id"],
                    i["name"],
                    i.get("brand", ""),
                    i.get("brand_item_type"),
                    i.get("is_active", True),
                    i.get("is_deleted", False),
                    i.get("category_name"),
                    i.get("item_type", "supplied_item"),
                    i.get("created"),
                    i.get("modified"),
                ],
            )

    def _seed_brand_item_branches(self, items):
        for i in items:
            for bid in i.get("active_branches", []):
                try:
                    self.conn.execute(
                        "INSERT INTO brand_item_branches VALUES (?,?)", [i["id"], bid]
                    )
                except Exception:
                    pass

    def _seed_purchasing_info(self, items):
        for i in items:
            for pi in i.get("item_body", {}).get("purchasing_info", []):
                self.conn.execute(
                    "INSERT INTO brand_item_purchasing_info (id,brand_item_id,supplier_id,unit,price,price_including_tax,currency,tax_percentage,supplier_code,supplier_name,min_order_quantity,is_main_purchasing_order_info) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        str(uuid.uuid4()),
                        i["id"],
                        pi.get("supplier", ""),
                        json.dumps(pi.get("unit", {})),
                        pi.get("price", 0),
                        pi.get("price_including_tax", 0),
                        pi.get("currency", "euro"),
                        pi.get("tax_percentage", 0),
                        pi.get("supplier_code"),
                        pi.get("supplier_name"),
                        pi.get("min_order_quantity"),
                        pi.get("is_main_purchasing_order_info", False),
                    ],
                )

    def _seed_batch_recipes(self, items):
        for i in items:
            if i.get("item_type") != "batch_item":
                continue
            body = i.get("item_body", {})
            self.conn.execute(
                "INSERT INTO batch_recipes VALUES (?,?,?,?,?,?)",
                [
                    i["id"],
                    body.get("name", i["name"]),
                    body.get("yield_size", 1),
                    body.get("yield_unit_of_measure", "each"),
                    body.get("prep_time"),
                    body.get("shelf_life"),
                ],
            )

    def _seed_batch_recipe_ingredients(self, items):
        for i in items:
            if i.get("item_type") != "batch_item":
                continue
            for ing in i.get("item_body", {}).get("batch_ingredient", []):
                self.conn.execute(
                    "INSERT INTO batch_recipe_ingredients VALUES (?,?,?,?,?)",
                    [
                        str(uuid.uuid4()),
                        i["id"],
                        ing.get("brand_item", ""),
                        ing.get("quantity", 0),
                        ing.get("unit_of_measure", "each"),
                    ],
                )

    def _seed_menu_items(self, items):
        for i in items:
            self.conn.execute(
                "INSERT INTO menu_items (id,name,brand_id,target_sale_price,status,is_deleted) VALUES (?,?,?,?,?,?)",
                [
                    i["id"],
                    i["name"],
                    i.get("brand", ""),
                    i.get("target_sale_price", 0),
                    i.get("status", "inactive"),
                    i.get("is_deleted", False),
                ],
            )

    def _seed_menu_item_branches(self, items):
        for i in items:
            for bid in i.get("active_branches", []):
                try:
                    self.conn.execute(
                        "INSERT INTO menu_item_branches VALUES (?,?)", [i["id"], bid]
                    )
                except Exception:
                    pass

    def _seed_menu_ingredients(self, items):
        for i in items:
            for ing in i.get("menu_ingredients", []):
                unit_id = ing.get("unit_of_measure", "each")
                self._ensure_unit(unit_id)
                try:
                    self.conn.execute(
                        "INSERT INTO menu_ingredients (id,menu_item_id,brand_item_id,quantity,unit_id) VALUES (?,?,?,?,?)",
                        [
                            str(uuid.uuid4()),
                            i["id"],
                            ing.get("brand_item", ""),
                            ing.get("quantity", 0),
                            unit_id,
                        ],
                    )
                except Exception:
                    pass

    def _ensure_unit(self, unit_id: str):
        """Ensure a unit exists in the units table (id = unit_of_measure string)."""
        if not unit_id:
            unit_id = "each"
        try:
            self.conn.execute(
                "INSERT INTO units (id, name, symbol) VALUES (?, ?, ?)",
                [
                    unit_id,
                    unit_id.capitalize(),
                    unit_id[:2] if len(unit_id) >= 2 else unit_id,
                ],
            )
        except Exception:
            pass

    def _seed_inventory_insights(self):
        self._all_insights_data = []
        for branch_name in _get_available_branches():
            try:
                insights_data = _load_branch_json(
                    branch_name, "inventory/insights.json"
                )
            except FileNotFoundError:
                logger.debug(
                    "No inventory insights file for branch %s on %s",
                    branch_name,
                    LATEST_DATE,
                )
                continue

            data = insights_data.get("data", {})
            if not data:
                continue

            insight_id = data.get("id")
            end_date = data.get("end_date") or ""
            existing_idx = next(
                (i for i, d in enumerate(self._all_insights_data) if d["id"] == insight_id),
                None,
            )
            if existing_idx is not None:
                existing = self._all_insights_data[existing_idx]
                if end_date <= (existing.get("end_date") or ""):
                    logger.debug(
                        "Skipping duplicate insight %s for %s (existing has later end_date)",
                        insight_id,
                        branch_name,
                    )
                    continue
                self._all_insights_data.pop(existing_idx)
                self.conn.execute(
                    "DELETE FROM inventory_insights WHERE id = ?", (insight_id,)
                )
                logger.debug(
                    "Replacing duplicate insight %s with later end_date %s",
                    insight_id,
                    end_date,
                )

            report = data.get("inventory_report", {})
            cost_of_sales = report.get("cost_of_sales", {})
            cos_categories = cost_of_sales.get("categories", {})
            theoretical_cos = report.get("theoretical_cost_of_sales", {})
            tcos_categories = theoretical_cos.get("categories", {})
            gross_profit = report.get("gross_profit", {})
            gp_actual = gross_profit.get("actual", {})
            gp_actual_categories = gp_actual.get("categories", {})
            gp_theoretical = gross_profit.get("theoretical", {})
            gp_theoretical_categories = gp_theoretical.get("categories", {})
            waste = report.get("waste", {})
            waste_accounted = waste.get("categories", {}).get("accounted", {})
            waste_accounted_categories = waste_accounted.get("categories", {})
            waste_unaccounted = waste.get("categories", {}).get("unaccounted", {})
            waste_unaccounted_categories = waste_unaccounted.get("categories", {})
            variance = report.get("variance", {})
            surplus_categories = variance.get("surplus_categories", {})
            sales_categories = report.get("sales_categories", {})
            health = report.get("health", {})

            self.conn.execute(
                """INSERT INTO inventory_insights
                   (id, created, modified, is_deleted, start_date, end_date,
                    opening_count_id, closing_count_id, brand_id, branch_id,
                    version, is_period_locked, sales, total_assigned_sales,
                    cost_of_sales_total, cost_of_sales_food, cost_of_sales_beverage, cost_of_sales_miscellaneous,
                    theoretical_cos_total, theoretical_cos_food, theoretical_cos_beverage, theoretical_cos_miscellaneous,
                    gp_actual_total, gp_actual_food, gp_actual_beverage, gp_actual_miscellaneous,
                    gp_theoretical_total, gp_theoretical_food, gp_theoretical_beverage, gp_theoretical_miscellaneous,
                    waste_total, waste_accounted_total, waste_accounted_food, waste_accounted_beverage, waste_accounted_miscellaneous,
                    waste_unaccounted_total, waste_unaccounted_food, waste_unaccounted_beverage, waste_unaccounted_miscellaneous,
                    variance_total, gp_variance_total, cogs_variance_total,
                    variance_accounted_waste, variance_unaccounted_waste, variance_unaccounted_surplus,
                    surplus_food, surplus_beverage, surplus_miscellaneous,
                    sales_food, sales_beverage, sales_miscellaneous,
                    health_issues, business_recommendations, using_consistent_variance)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    insight_id,
                    data.get("created"),
                    data.get("modified"),
                    data.get("is_deleted", False),
                    data.get("start_date"),
                    data.get("end_date"),
                    data.get("opening_count"),
                    data.get("closing_count"),
                    data.get("brand"),
                    data.get("branch"),
                    data.get("version"),
                    data.get("is_period_locked"),
                    report.get("sales"),
                    report.get("total_assigned_sales"),
                    cost_of_sales.get("total"),
                    cos_categories.get("food"),
                    cos_categories.get("beverage"),
                    cos_categories.get("miscellaneous"),
                    theoretical_cos.get("total"),
                    tcos_categories.get("food"),
                    tcos_categories.get("beverage"),
                    tcos_categories.get("miscellaneous"),
                    gp_actual.get("total"),
                    gp_actual_categories.get("food"),
                    gp_actual_categories.get("beverage"),
                    gp_actual_categories.get("miscellaneous"),
                    gp_theoretical.get("total"),
                    gp_theoretical_categories.get("food"),
                    gp_theoretical_categories.get("beverage"),
                    gp_theoretical_categories.get("miscellaneous"),
                    waste.get("total"),
                    waste_accounted.get("total"),
                    waste_accounted_categories.get("food"),
                    waste_accounted_categories.get("beverage"),
                    waste_accounted_categories.get("miscellaneous"),
                    waste_unaccounted.get("total"),
                    waste_unaccounted_categories.get("food"),
                    waste_unaccounted_categories.get("beverage"),
                    waste_unaccounted_categories.get("miscellaneous"),
                    variance.get("variance_total"),
                    variance.get("gp_variance_total"),
                    variance.get("cogs_variance_total"),
                    variance.get("accounted_waste"),
                    variance.get("unaccounted_waste"),
                    variance.get("unaccounted_surplus"),
                    surplus_categories.get("food"),
                    surplus_categories.get("beverage"),
                    surplus_categories.get("miscellaneous"),
                    sales_categories.get("food"),
                    sales_categories.get("beverage"),
                    sales_categories.get("miscellaneous"),
                    json.dumps(health.get("issues", [])),
                    json.dumps(health.get("business_recommendations", [])),
                    report.get("using_consistent_variance"),
                ],
            )
            self._all_insights_data.append(
                {
                    "id": insight_id,
                    "end_date": end_date,
                    "waste_items": waste.get("items", []),
                    "daily_reports": waste.get("report", []),
                }
            )

    def _seed_inventory_insight_waste_items(self):
        if not hasattr(self, "_all_insights_data") or not self._all_insights_data:
            return
        for insight_data in self._all_insights_data:
            insight_id = insight_data["id"]
            for item in insight_data["waste_items"]:
                self.conn.execute(
                    """INSERT INTO inventory_insight_waste_items
                       (id, inventory_insight_id, name, quantity, display_quantity, value, reason, display_unit)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        str(uuid.uuid4()),
                        insight_id,
                        item.get("name", ""),
                        item.get("quantity", 0),
                        item.get("display_quantity"),
                        item.get("value", 0),
                        item.get("reason", ""),
                        json.dumps(item.get("display_unit")),
                    ],
                )

    def _seed_inventory_insight_daily_reports(self):
        if not hasattr(self, "_all_insights_data") or not self._all_insights_data:
            return
        for insight_data in self._all_insights_data:
            insight_id = insight_data["id"]
            for report in insight_data["daily_reports"]:
                waste = report.get("waste", {})
                accounted = waste.get("accounted", {})
                accounted_categories = accounted.get("categories", {})
                unaccounted = waste.get("unaccounted", {})
                unaccounted_categories = unaccounted.get("categories", {})
                self.conn.execute(
                    """INSERT INTO inventory_insight_daily_reports
                       (id, inventory_insight_id, report_date, sales,
                        accounted_waste_total, accounted_waste_food, accounted_waste_beverage, accounted_waste_miscellaneous,
                        unaccounted_waste_total, unaccounted_waste_food, unaccounted_waste_beverage, unaccounted_waste_miscellaneous)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        str(uuid.uuid4()),
                        insight_id,
                        report.get("date"),
                        report.get("sales"),
                        accounted.get("total"),
                        accounted_categories.get("food"),
                        accounted_categories.get("beverage"),
                        accounted_categories.get("miscellaneous"),
                        unaccounted.get("total"),
                        unaccounted_categories.get("food"),
                        unaccounted_categories.get("beverage"),
                        unaccounted_categories.get("miscellaneous"),
                    ],
                )

    def _seed_waste_logs(self):
        seen_waste_ids = set()
        for branch_name in _get_available_branches():
            try:
                waste_data = _load_branch_json(branch_name, "inventory/waste.json")
            except FileNotFoundError:
                logger.debug(
                    "No waste file for branch %s on %s", branch_name, LATEST_DATE
                )
                continue

            waste_list = waste_data.get("wasteList", [])
            for w in waste_list:
                wid = w.get("id")
                if not wid or wid in seen_waste_ids:
                    continue
                seen_waste_ids.add(wid)

                body = w.get("stock_action_body", {})
                meta = w.get("stock_action_meta", {})
                logged = w.get("loggedBy", {})

                try:
                    self.conn.execute(
                        """INSERT INTO waste_logs
                           (id, created, modified, is_deleted, stock_action_type, stock_action_cls,
                            brand_id, branch_ids, external_brand_id, external_branch_ids,
                            logged_by_id, logged_by_name, logged_by_profile_picture, is_stock_locked)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [
                            wid,
                            w.get("created"),
                            w.get("modified"),
                            w.get("is_deleted", False),
                            w.get("stock_action_type", "stock_wasted"),
                            body.get("_cls"),
                            meta.get("brand", ""),
                            json.dumps(meta.get("branches", [])),
                            meta.get("external_brand"),
                            json.dumps(meta.get("external_branches", [])),
                            body.get("logged_by_id") or logged.get("_id"),
                            logged.get("name"),
                            logged.get("profilePicture"),
                            w.get("is_stock_locked", False),
                        ],
                    )
                except Exception as e:
                    logger.debug("Waste log insert skip %s: %s", wid, e)
                    continue

                for bic in body.get("brand_item_counts", []):
                    item_id = str(uuid.uuid4())
                    try:
                        self.conn.execute(
                            """INSERT INTO waste_log_items
                               (id, waste_log_id, brand_item_id, waste_reason, is_should_have, item_cls)
                               VALUES (?, ?, ?, ?, ?, ?)""",
                            [
                                item_id,
                                wid,
                                bic.get("brand_item", ""),
                                bic.get("waste_reason"),
                                bic.get("is_should_have"),
                                bic.get("_cls"),
                            ],
                        )
                    except Exception:
                        continue

                    for uc in bic.get("unit_counts", []):
                        ubody = uc.get("unit", {}).get("unit_body", {})
                        try:
                            self.conn.execute(
                                """INSERT INTO waste_log_item_unit_counts
                                   (id, waste_log_item_id, unit_type, unit_cls, unit_of_measure, unit_label,
                                    package_size, packages_per_case, is_used_in_counts, quantity,
                                    invoice_quantity, invoice_price_per_unit, invoice_currency, count_cls)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                [
                                    str(uuid.uuid4()),
                                    item_id,
                                    uc.get("unit", {}).get("unit_type", ""),
                                    ubody.get("_cls"),
                                    ubody.get("unit_of_measure"),
                                    uc.get("unit", {}).get("unit_label"),
                                    ubody.get("package_size"),
                                    ubody.get("packages_per_case"),
                                    uc.get("unit", {}).get("is_used_in_counts"),
                                    uc.get("quantity"),
                                    uc.get("invoice_quantity"),
                                    uc.get("invoice_price_per_unit"),
                                    uc.get("invoice_currency"),
                                    uc.get("_cls"),
                                ],
                            )
                        except Exception:
                            pass

                for mic in body.get("menu_item_counts", []):
                    try:
                        self.conn.execute(
                            """INSERT INTO waste_log_menu_item_counts
                               (id, waste_log_id, menu_item_id, unit_counts, waste_reason)
                               VALUES (?, ?, ?, ?, ?)""",
                            [
                                str(uuid.uuid4()),
                                wid,
                                mic.get("menu_item"),
                                json.dumps(mic.get("unit_counts", [])),
                                mic.get("waste_reason"),
                            ],
                        )
                    except Exception:
                        pass

                for mbic in body.get("menu_brand_item_counts", []):
                    try:
                        self.conn.execute(
                            """INSERT INTO waste_log_menu_brand_item_counts
                               (id, waste_log_id, brand_item_id, menu_item_id, unit_counts, waste_reason)
                               VALUES (?, ?, ?, ?, ?, ?)""",
                            [
                                str(uuid.uuid4()),
                                wid,
                                mbic.get("brand_item"),
                                mbic.get("menu_item"),
                                json.dumps(mbic.get("unit_counts", [])),
                                mbic.get("waste_reason"),
                            ],
                        )
                    except Exception:
                        pass

    def _seed_purchase_orders(self):
        """Load purchase orders from each branch's inventory/purchase_orders.json."""
        seen_po_ids = set()
        for branch_name in _get_available_branches():
            try:
                po_data = _load_branch_json(
                    branch_name, "inventory/purchase_orders.json"
                )
            except FileNotFoundError:
                logger.debug(
                    "No purchase orders file for branch %s on %s",
                    branch_name,
                    LATEST_DATE,
                )
                continue

            orders = po_data.get("purchaseOrders", [])
            for po in orders:
                po_id = po.get("id")
                if not po_id or po_id in seen_po_ids:
                    continue
                seen_po_ids.add(po_id)

                try:
                    self.conn.execute(
                        """INSERT INTO purchase_orders
                           (id, status, branch_id, external_branch_id, supplier_id,
                            sender_external_id, sender_email, recipient_email, email_content,
                            sent_date, delivery_date, supplier_sent_at, purchase_order_number,
                            comments, expected_price, is_deleted, created, modified,
                            supplier_order_status, supplier_order_status_time,
                            scanned_invoice, edi_order_id, ocr_scan_metrics, is_stock_locked)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [
                            po_id,
                            po.get("status", "pending"),
                            po.get("branch", ""),
                            po.get("external_branch_id"),
                            po.get("supplier", ""),
                            po.get("sender_external_id"),
                            po.get("sender_email"),
                            po.get("recipient_email", ""),
                            po.get("email_content") or "",
                            po.get("sent_date"),
                            po.get("delivery_date"),
                            po.get("supplier_sent_at"),
                            po.get("purchase_order_number", ""),
                            po.get("comments") or "",
                            po.get("expected_price"),
                            po.get("is_deleted", False),
                            po.get("created"),
                            po.get("modified"),
                            po.get("supplier_order_status"),
                            po.get("supplier_order_status_time"),
                            json.dumps(po.get("scanned_invoice") or {}),
                            po.get("edi_order_id"),
                            (
                                json.dumps(po.get("ocr_scan_metrics"))
                                if po.get("ocr_scan_metrics")
                                else None
                            ),
                            po.get("is_stock_locked", False),
                        ],
                    )
                except Exception as e:
                    logger.debug("Purchase order insert skip %s: %s", po_id, e)
                    continue

                for bic in po.get("brand_item_counts", []):
                    item_id = str(uuid.uuid4())
                    try:
                        self.conn.execute(
                            """INSERT INTO purchase_order_items
                               (id, purchase_order_id, brand_item_id, waste_reason)
                               VALUES (?, ?, ?, ?)""",
                            [
                                item_id,
                                po_id,
                                bic.get("brand_item", ""),
                                bic.get("waste_reason"),
                            ],
                        )
                    except Exception:
                        continue

                    for uc in bic.get("unit_counts", []):
                        try:
                            self.conn.execute(
                                """INSERT INTO purchase_order_item_unit_counts
                                   (id, purchase_order_item_id, unit, quantity, supplier_code,
                                    invoice_quantity, invoice_price_per_unit,
                                    invoice_price_per_unit_including_tax, invoice_currency,
                                    taxes, actual_taxes)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                [
                                    str(uuid.uuid4()),
                                    item_id,
                                    json.dumps(uc.get("unit", {})),
                                    uc.get("quantity", 0),
                                    uc.get("supplier_code"),
                                    uc.get("invoice_quantity"),
                                    uc.get("invoice_price_per_unit"),
                                    uc.get("invoice_price_per_unit_including_tax"),
                                    uc.get("invoice_currency"),
                                    json.dumps(uc.get("taxes", [])),
                                    json.dumps(uc.get("actual_taxes", [])),
                                ],
                            )
                        except Exception:
                            pass

    def _seed_order_items_to_menu_items(self):
        path = DATA_DIR / "order_item_to_menu_items.csv"
        if not path.exists():
            logger.debug("No order_item_to_menu_items.csv at %s; skipping", path)
            return
        self.conn.execute(
            """
            INSERT INTO order_items_to_menu_items
            (order_item_id, order_id, order_item_order_id, order_item_external_product_id,
             pos_item_pos_id, order_item_external_product_name, pos_item_name,
             menu_item_name, menu_item_id, order_item_price, order_item_amount,
             order_created_at, order_status, order_total, order_tips, order_service_charge,
             brand_id, branch_id)
            SELECT
                ORDER_ITEM_ID,
                ORDER_ID,
                ORDER_ITEM_ORDER_ID,
                ORDER_ITEM_EXTERNAL_PRODUCT_ID,
                POS_ITEM_POS_ID,
                ORDER_ITEM_EXTERNAL_PRODUCT_NAME,
                POS_ITEM_NAME,
                MENU_ITEM_NAME,
                MENU_ITEM_ID,
                ORDER_ITEM_PRICE,
                ORDER_ITEM_AMOUNT,
                ORDER_CREATED_AT,
                ORDER_STATUS,
                ORDER_TOTAL,
                ORDER_TIPS,
                ORDER_SERVICE_CHARGE,
                BRAND_ID,
                BRANCH_ID
            FROM read_csv_auto(?)
            """,
            [str(path)],
        )

    def _seed_sales_hourly(self):
        path = DATA_DIR / "hourly_sales.csv"
        if not path.exists():
            logger.debug("No hourly_sales.csv at %s; skipping sales_hourly", path)
            return
        self.conn.execute(
            """
            INSERT INTO sales_hourly
            (id, hour, tips, branch_id, sales_total, orders_total,
             sales_dine_in, sales_pick_up, orders_dine_in, orders_pick_up,
             sales_delivery, service_charge, mean_dwell_time, orders_delivery,
             mean_cheque_size, mean_cheque_size_dine_in, mean_cheque_size_pick_up, mean_cheque_size_delivery)
            SELECT
                ID, HOUR, TIPS, BRANCH_ID,
                COALESCE(CAST(ROUND(SALES_TOTAL * 100) AS BIGINT), 0),
                COALESCE(CAST(ORDERS_TOTAL AS BIGINT), 0),
                COALESCE(CAST(ROUND(SALES_DINE_IN * 100) AS BIGINT), 0),
                COALESCE(CAST(ROUND(SALES_PICK_UP * 100) AS BIGINT), 0),
                COALESCE(CAST(ORDERS_DINE_IN AS BIGINT), 0),
                COALESCE(CAST(ORDERS_PICK_UP AS BIGINT), 0),
                COALESCE(CAST(ROUND(SALES_DELIVERY * 100) AS BIGINT), 0),
                COALESCE(CAST(ROUND(SERVICE_CHARGE * 100) AS BIGINT), 0),
                MEAN_DWELL_TIME,
                COALESCE(CAST(ORDERS_DELIVERY AS BIGINT), 0),
                COALESCE(CAST(ROUND(MEAN_CHEQUE_SIZE * 100) AS BIGINT), 0),
                COALESCE(CAST(MEAN_CHEQUE_SIZE_DINE_IN AS BIGINT), 0),
                COALESCE(CAST(MEAN_CHEQUE_SIZE_PICK_UP AS BIGINT), 0),
                COALESCE(CAST(MEAN_CHEQUE_SIZE_DELIVERY AS BIGINT), 0)
            FROM read_csv_auto(?)
            """,
            [str(path)],
        )

        for i in range(24):
            logger.warning(
                "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
            )
            logger.warning("!!!!!!! HACK BECAUSE OF MISSING DATA !!!!!!!")
            logger.warning(
                "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
            )
        self.conn.execute(
            """
            WITH max_id AS (
                SELECT COALESCE(MAX(id), 0) AS mx
                FROM sales_hourly
            )
            INSERT INTO sales_hourly (
                id,
                hour,
                tips,
                branch_id,
                sales_total,
                orders_total,
                sales_dine_in,
                sales_pick_up,
                orders_dine_in,
                orders_pick_up,
                sales_delivery,
                service_charge,
                mean_dwell_time,
                orders_delivery,
                mean_cheque_size,
                mean_cheque_size_dine_in,
                mean_cheque_size_pick_up,
                mean_cheque_size_delivery
            )
            SELECT
                m.mx + ROW_NUMBER() OVER (ORDER BY s.id) AS id,
                s.hour + INTERVAL '1 day' AS hour,
                s.tips,
                s.branch_id,
                s.sales_total,
                s.orders_total,
                s.sales_dine_in,
                s.sales_pick_up,
                s.orders_dine_in,
                s.orders_pick_up,
                s.sales_delivery,
                s.service_charge,
                s.mean_dwell_time,
                s.orders_delivery,
                s.mean_cheque_size,
                s.mean_cheque_size_dine_in,
                s.mean_cheque_size_pick_up,
                s.mean_cheque_size_delivery
            FROM sales_hourly s
            CROSS JOIN max_id m
            WHERE CAST(s.hour AS DATE) = DATE '2026-02-18';            
            """
        )

    def _seed_sales_forecast(self):
        path = DATA_DIR / "sales_forecast.csv"
        if not path.exists():
            logger.debug("No sales_forecast.csv at %s; skipping sales_forecast", path)
            return
        self.conn.execute(
            """
            INSERT INTO sales_forecast
            (id, branch_id, sales_total, days_horizon, orders_total,
             brand_bson_id, forecast_time, pos_time_zone,
             sales_dine_in, sales_pick_up, branch_bson_id,
             orders_dine_in, orders_pick_up, sales_delivery,
             generation_time, orders_delivery)
            SELECT
                ID,
                BRANCH_ID,
                COALESCE(CAST(SALES_DINE_IN + SALES_PICK_UP + SALES_DELIVERY AS BIGINT), 0),
                COALESCE(CAST(DAYS_HORIZON AS INTEGER), 0),
                COALESCE(CAST(ORDERS_TOTAL AS BIGINT), 0),
                BRAND_BSON_ID,
                FORECAST_TIME,
                POS_TIME_ZONE,
                COALESCE(CAST(SALES_DINE_IN AS BIGINT), 0),
                COALESCE(CAST(SALES_PICK_UP AS BIGINT), 0),
                BRANCH_BSON_ID,
                COALESCE(CAST(ORDERS_DINE_IN AS BIGINT), 0),
                COALESCE(CAST(ORDERS_PICK_UP AS BIGINT), 0),
                COALESCE(CAST(SALES_DELIVERY AS BIGINT), 0),
                GENERATION_TIME,
                COALESCE(CAST(ORDERS_DELIVERY AS BIGINT), 0)
            FROM read_csv_auto(?)
            """,
            [str(path)],
        )


_db: Database | None = None


def init_db(*, populate: bool = True) -> Database:
    global _db
    _db = Database(populate=populate)
    return _db


def get_db() -> Database:
    if _db is None:
        raise RuntimeError(
            "Database not initialized; call init_db() first (e.g. from run.py)."
        )
    return _db

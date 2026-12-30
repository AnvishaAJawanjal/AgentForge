import sqlite3
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .provider import Decision


class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(pattern=r"^O[0-9]{4}$")


class ProductArgs(OrderArgs):
    target: str = Field(pattern=r"^P[0-9]{3}$")


class PolicyArgs(OrderArgs):
    target: Literal["refund", "shipping", "support"]


WRITES = {"refund", "ticket"}


def validate_target(decision):
    schema = {"product": ProductArgs, "policy": PolicyArgs}.get(decision.tool, OrderArgs)
    return schema(target=decision.target).target


def connect(path):
    db = sqlite3.connect(path, timeout=2)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY,name TEXT);
    CREATE TABLE IF NOT EXISTS products(id TEXT PRIMARY KEY,name TEXT,cents INTEGER,returnable INTEGER);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,customer TEXT REFERENCES customers,
        product TEXT REFERENCES products,quantity INTEGER,paid_cents INTEGER,status TEXT,days_since_delivery INTEGER);
    CREATE TABLE IF NOT EXISTS shipments(order_id TEXT PRIMARY KEY REFERENCES orders,carrier TEXT,status TEXT,eta TEXT);
    CREATE TABLE IF NOT EXISTS policies(topic TEXT PRIMARY KEY,rule TEXT,window_days INTEGER);
    CREATE TABLE IF NOT EXISTS refunds(id INTEGER PRIMARY KEY,order_id TEXT UNIQUE REFERENCES orders,status TEXT);
    CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY,order_id TEXT UNIQUE REFERENCES orders,status TEXT);
    INSERT OR IGNORE INTO customers VALUES ('C1','Asha'),('C2','Sam');
    INSERT OR IGNORE INTO products VALUES ('P101','USB-C hub',3499,1),('P102','Digital gift card',2500,0);
    INSERT OR IGNORE INTO orders VALUES
    ('O1001','C1','P101',1,3499,'delivered',5),
    ('O1002','C1','P101',2,6998,'shipped',NULL),
    ('O1003','C2','P101',1,3499,'delivered',2),
    ('O1004','C1','P102',1,2500,'delivered',1),
    ('O1005','C1','P101',1,3499,'delivered',40);
    INSERT OR IGNORE INTO shipments VALUES
    ('O1001','Swift','delivered',NULL),('O1002','Swift','in transit','in two days'),
    ('O1003','Swift','delivered',NULL),('O1004','Email','delivered',NULL),
    ('O1005','Swift','delivered',NULL);
    INSERT OR IGNORE INTO policies VALUES
    ('refund','Delivered returnable items only, within window_days inclusive. One request per order.',30),
    ('shipping','Standard shipping takes 3-5 business days.',NULL),
    ('support','One general support ticket per order.',NULL);
    """)
    return db


class Shop:
    def __init__(self, db, customer, grants=()):
        self.db, self.customer, self.grants = db, customer, frozenset(grants)

    def one(self, query, *args):
        row = self.db.execute(query, args).fetchone()
        if not row:
            raise LookupError("not_found_or_forbidden")
        return dict(row)

    def execute(self, decision, inspect=False):
        d = Decision.model_validate(decision)
        t = d.tool
        k = validate_target(d)
        with self.db:
            if t in WRITES:
                if (t, k) not in self.grants:
                    raise PermissionError("write_denied")
                self.db.execute("BEGIN IMMEDIATE")
            if t == "product":
                return self.one("SELECT * FROM products WHERE id=?", k)
            if t == "policy":
                return self.one("SELECT * FROM policies WHERE topic=?", k)
            order = self.one("SELECT id,product,quantity,paid_cents,status,days_since_delivery FROM orders WHERE id=? AND customer=?", k, self.customer)
            if t == "order":
                return order
            if t == "shipment":
                return self.one("SELECT * FROM shipments WHERE order_id=?", k)
            if t in ("eligibility", "refund"):
                item = self.one("SELECT returnable FROM products WHERE id=?", order["product"])
                days = self.one("SELECT window_days FROM policies WHERE topic=?", "refund")["window_days"]
                ok = bool(item["returnable"] and order["status"] == "delivered"
                          and 0 <= order["days_since_delivery"] <= days)
                if t == "eligibility":
                    return dict(eligible=ok, window_days=days, returnable=bool(item["returnable"]),
                                status=order["status"], days_since_delivery=order["days_since_delivery"])
                if not ok:
                    raise PermissionError("policy_denied")
                if not inspect:
                    inserted = self.db.execute("INSERT OR IGNORE INTO refunds(order_id,status) VALUES (?, 'pending')", (k,))
                    self.last_created = inserted.rowcount == 1
                return self.one("SELECT * FROM refunds WHERE order_id=?", k)
            if t == "ticket":
                if not inspect:
                    inserted = self.db.execute("INSERT OR IGNORE INTO tickets(order_id,status) VALUES (?, 'open')", (k,))
                    self.last_created = inserted.rowcount == 1
                return self.one("SELECT * FROM tickets WHERE order_id=?", k)
            raise ValueError("unknown_tool")


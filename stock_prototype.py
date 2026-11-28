
import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE products(
  id INTEGER PRIMARY KEY, barcode TEXT UNIQUE, name TEXT,
  base_unit TEXT, pack_size REAL DEFAULT 1);          -- เช่น ml, 1000
CREATE TABLE lots(
  id INTEGER PRIMARY KEY, product_id INT, expiry TEXT,   -- 'YYYY-MM-DD' หรือ NULL
  cost_per_base REAL, qty_remaining REAL, received_at TEXT);
CREATE TABLE movements(
  id INTEGER PRIMARY KEY, ts TEXT, product_id INT, lot_id INT,
  type TEXT,            -- receive | use | damage | expired | adjust
  qty REAL,             -- บวก=เข้า ลบ=ออก (หน่วยฐาน)
  unit_cost REAL, ref TEXT);
CREATE TABLE services(id INTEGER PRIMARY KEY, name TEXT, price REAL);
CREATE TABLE service_items(service_id INT, product_id INT, qty_base REAL);
CREATE TABLE sales(id INTEGER PRIMARY KEY, ts TEXT, service_id INT, price REAL);
"""


class InsufficientStock(Exception):
    pass


class Shop:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---------- master data ----------
    def add_product(self, barcode, name, base_unit="pcs", pack_size=1):
        cur = self.db.execute(
            "INSERT INTO products(barcode,name,base_unit,pack_size) VALUES(?,?,?,?)",
            (barcode, name, base_unit, pack_size))
        self.db.commit()
        return cur.lastrowid

    def add_service(self, name, price, recipe):
        """recipe = [(product_id, qty_base), ...]"""
        cur = self.db.execute("INSERT INTO services(name,price) VALUES(?,?)", (name, price))
        sid = cur.lastrowid
        self.db.executemany("INSERT INTO service_items VALUES(?,?,?)",
                            [(sid, p, q) for p, q in recipe])
        self.db.commit()
        return sid

    # ---------- รับของเข้า ----------
    def receive(self, barcode, groups, cost_per_pack, ts=None):
        """groups = [(จำนวนแพ็ค/ขวด, 'YYYY-MM-DD'), ...]  1 กลุ่มวันหมดอายุ = 1 ล็อต"""
        ts = ts or date.today().isoformat()
        p = self.db.execute("SELECT * FROM products WHERE barcode=?", (barcode,)).fetchone()
        if not p:
            raise ValueError("ไม่พบบาร์โค้ด")
        cost_base = cost_per_pack / p["pack_size"]
        with self.db:
            for packs, expiry in groups:
                qty = packs * p["pack_size"]
                cur = self.db.execute(
                    "INSERT INTO lots(product_id,expiry,cost_per_base,qty_remaining,received_at)"
                    " VALUES(?,?,?,?,?)", (p["id"], expiry, cost_base, qty, ts))
                self.db.execute(
                    "INSERT INTO movements(ts,product_id,lot_id,type,qty,unit_cost,ref)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (ts, p["id"], cur.lastrowid, "receive", qty, cost_base, "receive"))

    # ---------- แกนหลัก: ตัดสต็อก FEFO ----------
    def _deduct(self, product_id, qty, mtype, ref, ts):
        lots = self.db.execute(
            "SELECT * FROM lots WHERE product_id=? AND qty_remaining>0"
            " AND (expiry IS NULL OR expiry>=?)"
            " ORDER BY expiry IS NULL, expiry, id", (product_id, ts)).fetchall()
        need, cost = qty, 0.0
        for lot in lots:
            if need <= 1e-9:
                break
            take = min(lot["qty_remaining"], need)
            self.db.execute("UPDATE lots SET qty_remaining=qty_remaining-? WHERE id=?",
                            (take, lot["id"]))
            self.db.execute(
                "INSERT INTO movements(ts,product_id,lot_id,type,qty,unit_cost,ref)"
                " VALUES(?,?,?,?,?,?,?)",
                (ts, product_id, lot["id"], mtype, -take, lot["cost_per_base"], ref))
            cost += take * lot["cost_per_base"]
            need -= take
        if need > 1e-9:
            raise InsufficientStock(f"สินค้า id={product_id} ขาดอีก {need:g}")
        return cost

    def do_service(self, service_id, ts=None):
        """ปิดบริการ 1 ครั้ง: ตัดวัตถุดิบทุกตัวตามสูตร + บันทึกรายได้ (all-or-nothing)"""
        ts = ts or date.today().isoformat()
        svc = self.db.execute("SELECT * FROM services WHERE id=?", (service_id,)).fetchone()
        items = self.db.execute("SELECT * FROM service_items WHERE service_id=?",
                                (service_id,)).fetchall()
        try:
            with self.db:  # error ตรงไหน = rollback ทั้งหมด
                cur = self.db.execute("INSERT INTO sales(ts,service_id,price) VALUES(?,?,?)",
                                      (ts, service_id, svc["price"]))
                total = sum(self._deduct(i["product_id"], i["qty_base"], "use",
                                         f"sale:{cur.lastrowid}", ts) for i in items)
            return total
        except InsufficientStock:
            raise

    # ---------- เพิ่ม/ลด/ปรับ ----------
    def write_off(self, lot_id, qty, reason="damage", ts=None):
        """ของเสีย/แตก/หมดอายุ (reason: damage | expired) -> เป็นค่าใช้จ่าย ไม่ใช่ COGS"""
        ts = ts or date.today().isoformat()
        lot = self.db.execute("SELECT * FROM lots WHERE id=?", (lot_id,)).fetchone()
        if qty > lot["qty_remaining"]:
            raise InsufficientStock("ล็อตนี้เหลือไม่พอ")
        with self.db:
            self.db.execute("UPDATE lots SET qty_remaining=qty_remaining-? WHERE id=?", (qty, lot_id))
            self.db.execute(
                "INSERT INTO movements(ts,product_id,lot_id,type,qty,unit_cost,ref)"
                " VALUES(?,?,?,?,?,?,?)",
                (ts, lot["product_id"], lot_id, reason, -qty, lot["cost_per_base"], reason))

    def stock_count_adjust(self, lot_id, actual_qty, ts=None):
        """นับจริงไม่ตรง -> ปรับยอดล็อตให้เท่าที่นับ"""
        ts = ts or date.today().isoformat()
        lot = self.db.execute("SELECT * FROM lots WHERE id=?", (lot_id,)).fetchone()
        delta = actual_qty - lot["qty_remaining"]
        with self.db:
            self.db.execute("UPDATE lots SET qty_remaining=? WHERE id=?", (actual_qty, lot_id))
            self.db.execute(
                "INSERT INTO movements(ts,product_id,lot_id,type,qty,unit_cost,ref)"
                " VALUES(?,?,?,?,?,?,?)",
                (ts, lot["product_id"], lot_id, "adjust", delta, lot["cost_per_base"], "count"))

    # ---------- รายงาน ----------
    def stock_of(self, product_id):
        return self.db.execute("SELECT COALESCE(SUM(qty_remaining),0) FROM lots WHERE product_id=?",
                               (product_id,)).fetchone()[0]

    def expiring(self, today, within_days=30):
        return self.db.execute(
            "SELECT p.name, l.id lot_id, l.expiry, l.qty_remaining FROM lots l"
            " JOIN products p ON p.id=l.product_id"
            " WHERE l.qty_remaining>0 AND l.expiry IS NOT NULL"
            " AND julianday(l.expiry)-julianday(?) <= ? ORDER BY l.expiry",
            (today, within_days)).fetchall()

    def monthly_report(self, ym):  # 'YYYY-MM'
        rev = self.db.execute("SELECT COALESCE(SUM(price),0) FROM sales WHERE ts LIKE ?",
                              (ym + "%",)).fetchone()[0]
        q = ("SELECT COALESCE(SUM(-qty*unit_cost),0) FROM movements"
             " WHERE ts LIKE ? AND type IN ({})")
        cogs = self.db.execute(q.format("'use'"), (ym + "%",)).fetchone()[0]
        waste = self.db.execute(q.format("'damage','expired'"), (ym + "%",)).fetchone()[0]
        return {"revenue": rev, "cogs": round(cogs, 2), "waste": round(waste, 2),
                "gross_profit": round(rev - cogs, 2),
                "net_after_waste": round(rev - cogs - waste, 2)}


# =================== TESTS ===================
def run_tests():
    s = Shop()
    shampoo = s.add_product("8801", "แชมพู A", "ml", 1000)
    treat = s.add_product("8802", "ทรีตเมนต์ B", "g", 500)
    svc = s.add_service("สระ+ทรีตเมนต์", 300, [(shampoo, 50), (treat, 20)])

    # รับของ: แชมพู 2 กลุ่มวันหมดอายุ, ราคา 150/ขวด -> 0.15/ml
    s.receive("8801", [(1, "2026-12-31"), (1, "2027-03-15")], 150, ts="2026-11-01")
    s.receive("8802", [(1, "2027-06-01")], 400, ts="2026-11-01")
    assert s.stock_of(shampoo) == 2000

    # 1) FEFO: ตัดจากล็อตที่หมดอายุก่อน
    cost = s.do_service(svc, ts="2026-11-10")
    lots = s.db.execute("SELECT expiry, qty_remaining FROM lots WHERE product_id=? ORDER BY expiry",
                        (shampoo,)).fetchall()
    assert lots[0]["qty_remaining"] == 950 and lots[1]["qty_remaining"] == 1000
    assert round(cost, 2) == round(50 * 0.15 + 20 * 0.8, 2)  # 7.5 + 16 = 23.5

    # 2) ตัดข้ามล็อต: ล็อตแรกเหลือ 20 ml แต่ต้องใช้ 50
    s.stock_count_adjust(1, 20, ts="2026-11-11")
    s.do_service(svc, ts="2026-11-12")
    lots = s.db.execute("SELECT qty_remaining FROM lots WHERE product_id=? ORDER BY expiry",
                        (shampoo,)).fetchall()
    assert lots[0]["qty_remaining"] == 0 and lots[1]["qty_remaining"] == 970

    # 3) ข้ามล็อตที่หมดอายุแล้ว
    s.receive("8801", [(1, "2026-11-20")], 150, ts="2026-11-13")  # ล็อตนี้จะหมดอายุก่อน
    s.do_service(svc, ts="2026-11-25")  # หลัง 11-20 -> ต้องไม่แตะล็อตหมดอายุ
    expired_lot = s.db.execute("SELECT qty_remaining FROM lots WHERE expiry='2026-11-20'").fetchone()
    assert expired_lot["qty_remaining"] == 1000

    # 4) ของเสีย: ตัดล็อตหมดอายุทิ้ง -> ไปอยู่ waste ไม่ปน COGS
    s.write_off(4, 1000, "expired", ts="2026-11-26")
    r = s.monthly_report("2026-11")
    assert r["revenue"] == 900 and r["waste"] == 150.0
    assert r["cogs"] > 0 and r["gross_profit"] == round(900 - r["cogs"], 2)

    # 5) ไม่พอ -> rollback ทั้งบริการ (ไม่ตัดแชมพูไปครึ่งๆ)
    s.stock_count_adjust(2, 30, ts="2026-11-27")     # แชมพูเหลือ 30 ml
    before = s.stock_of(treat)
    try:
        s.do_service(svc, ts="2026-11-27")
        assert False, "ควร error"
    except InsufficientStock:
        pass
    assert s.stock_of(shampoo) == 30 and s.stock_of(treat) == before
    assert s.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 3  # ไม่มี sale ค้าง

    # 6) แจ้งเตือนใกล้หมดอายุ
    print("ใกล้หมดอายุ (30 วัน):", [dict(x) for x in s.expiring("2026-11-28", 30)])
    print("รายงานเดือน 2026-11:", r)
    print("\n✅ ผ่านทุกเทสต์")


if __name__ == "__main__":
    run_tests()

"""
Salon CRM & ERP - backend prototype v2 (ตาม user requirementที่เจเจ้แนบมาให้)



Flow:
 ลงทะเบียน -> ค้นหาด้วยเบอร์ (เตือนแพ้สารเคมี) -> เปิด Session (โต๊ะ=กำลังให้บริการ)
 -> ช่างเบิกสินค้า (ตัดสต็อก + บันทึกคนเบิก) -> บันทึกโน้ต/รูป
 -> ออกใบเสร็จ (Voucher/แพ็กเกจ) -> ชำระเงิน -> โต๊ะกลับเป็นว่าง
"""
from datetime import date
from stock_prototype import Shop, InsufficientStock

EXTRA_SCHEMA = """
CREATE TABLE customers(
  id INTEGER PRIMARY KEY, first_name TEXT, last_name TEXT, phone TEXT UNIQUE,
  birthday TEXT, address TEXT, allergies TEXT DEFAULT '');
CREATE TABLE staff(id INTEGER PRIMARY KEY, name TEXT, role TEXT);   -- staff | admin
CREATE TABLE salon_tables(id INTEGER PRIMARY KEY, name TEXT, status TEXT DEFAULT 'free');
CREATE TABLE sessions(
  id INTEGER PRIMARY KEY, customer_id INT, staff_id INT, table_id INT, service_id INT,
  status TEXT DEFAULT 'open',           -- open | billed | closed
  opened_at TEXT, closed_at TEXT);
CREATE TABLE service_history(
  id INTEGER PRIMARY KEY, session_id INT, customer_id INT, note TEXT,
  before_photo TEXT, after_photo TEXT);
CREATE TABLE vouchers(
  code TEXT PRIMARY KEY, customer_id INT, discount REAL, used INT DEFAULT 0);
CREATE TABLE packages(
  id INTEGER PRIMARY KEY, customer_id INT, service_id INT, uses_left INT);
CREATE TABLE receipts(
  id INTEGER PRIMARY KEY, session_id INT, subtotal REAL, discount REAL, total REAL,
  paid_by TEXT, ts TEXT);
"""


class TableBusy(Exception):
    pass


class SalonSystem(Shop):
    def __init__(self, path=":memory:"):
        super().__init__(path)
        self.db.executescript(EXTRA_SCHEMA)
        self.db.execute("ALTER TABLE movements ADD COLUMN staff_id INT")
        self.db.execute("ALTER TABLE movements ADD COLUMN session_id INT")
        self._ctx = None

    # ----- ตัดสต็อก: ใช้ของเดิม แต่แปะ "ใครเบิก/Session ไหน" ให้ทุก movement -----
    def _deduct(self, product_id, qty, mtype, ref, ts):
        before = self.db.execute("SELECT COALESCE(MAX(id),0) FROM movements").fetchone()[0]
        cost = super()._deduct(product_id, qty, mtype, ref, ts)
        if self._ctx:
            self.db.execute("UPDATE movements SET staff_id=?, session_id=? WHERE id>?",
                            (*self._ctx, before))
        return cost

    # ----- Customer -----
    def register_customer(self, first, last, phone, birthday="", address="", allergies=""):
        cur = self.db.execute(
            "INSERT INTO customers(first_name,last_name,phone,birthday,address,allergies)"
            " VALUES(?,?,?,?,?,?)", (first, last, phone, birthday, address, allergies))
        self.db.commit()
        return cur.lastrowid

    def search_customer(self, phone):
        """คืนข้อมูลลูกค้า + คำเตือนแพ้สารเคมี + ประวัติ + สิทธิ์คงเหลือ"""
        c = self.db.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone()
        if not c:
            return None
        hist = self.db.execute("SELECT note FROM service_history WHERE customer_id=?",
                               (c["id"],)).fetchall()
        pk = self.db.execute("SELECT * FROM packages WHERE customer_id=? AND uses_left>0",
                             (c["id"],)).fetchall()
        vc = self.db.execute("SELECT * FROM vouchers WHERE customer_id=? AND used=0",
                             (c["id"],)).fetchall()
        return {"customer": dict(c),
                "allergy_warning": c["allergies"] or None,
                "history": [h["note"] for h in hist],
                "packages": [dict(x) for x in pk], "vouchers": [dict(x) for x in vc]}

    # ----- Staff / Table / Session -----
    def add_staff(self, name, role="staff"):
        cur = self.db.execute("INSERT INTO staff(name,role) VALUES(?,?)", (name, role))
        self.db.commit()
        return cur.lastrowid

    def add_table(self, name):
        cur = self.db.execute("INSERT INTO salon_tables(name) VALUES(?)", (name,))
        self.db.commit()
        return cur.lastrowid

    def open_session(self, staff_id, customer_id, table_id, service_id, ts=None):
        ts = ts or date.today().isoformat()
        t = self.db.execute("SELECT * FROM salon_tables WHERE id=?", (table_id,)).fetchone()
        if t["status"] != "free":
            raise TableBusy(f"โต๊ะ {t['name']} ไม่ว่าง")
        with self.db:
            cur = self.db.execute(
                "INSERT INTO sessions(customer_id,staff_id,table_id,service_id,opened_at)"
                " VALUES(?,?,?,?,?)", (customer_id, staff_id, table_id, service_id, ts))
            self.db.execute("UPDATE salon_tables SET status='in_service' WHERE id=?", (table_id,))
        return cur.lastrowid

    def _open(self, session_id):
        s = self.db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if s["status"] != "open":
            raise ValueError("Session นี้ปิดหรือออกใบเสร็จแล้ว")
        return s

    # ----- เบิกสินค้า (ตัดสต็อก + บันทึกผู้เบิก) -----
    def use_product(self, session_id, product_id, qty_base, ts=None):
        """เบิกนอกสูตร/เพิ่มเติม ตามปริมาณจริงที่ช่างใช้"""
        ts = ts or date.today().isoformat()
        s = self._open(session_id)
        self._ctx = (s["staff_id"], session_id)
        try:
            with self.db:
                return self._deduct(product_id, qty_base, "use", f"session:{session_id}", ts)
        finally:
            self._ctx = None

    def use_formula(self, session_id, scale=1.0, ts=None):
        """เบิกตามสูตรของบริการใน Session (scale=2 ถ้าผมยาวใช้ 2 เท่า) ทั้งหมดหรือไม่เลย"""
        ts = ts or date.today().isoformat()
        s = self._open(session_id)
        items = self.db.execute("SELECT * FROM service_items WHERE service_id=?",
                                (s["service_id"],)).fetchall()
        self._ctx = (s["staff_id"], session_id)
        try:
            with self.db:
                return sum(self._deduct(i["product_id"], i["qty_base"] * scale, "use",
                                        f"session:{session_id}", ts) for i in items)
        finally:
            self._ctx = None

    def add_history(self, session_id, note, before_photo="", after_photo=""):
        s = self.db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        self.db.execute(
            "INSERT INTO service_history(session_id,customer_id,note,before_photo,after_photo)"
            " VALUES(?,?,?,?,?)", (session_id, s["customer_id"], note, before_photo, after_photo))
        self.db.commit()

    # ----- Voucher / Package -----
    def add_voucher(self, code, customer_id, discount):
        self.db.execute("INSERT INTO vouchers(code,customer_id,discount) VALUES(?,?,?)",
                        (code, customer_id, discount))
        self.db.commit()

    def add_package(self, customer_id, service_id, uses):
        cur = self.db.execute("INSERT INTO packages(customer_id,service_id,uses_left) VALUES(?,?,?)",
                              (customer_id, service_id, uses))
        self.db.commit()
        return cur.lastrowid

    # ----- Billing -----
    def bill(self, session_id, paid_by="cash", voucher_code=None, ts=None):
        """ออกใบเสร็จ: ราคาจากบริการ -> ใช้แพ็กเกจ (ถ้ามี) -> ใช้ voucher (ถ้ามี) -> ชำระเงิน"""
        ts = ts or date.today().isoformat()
        s = self._open(session_id)
        price = self.db.execute("SELECT price FROM services WHERE id=?",
                                (s["service_id"],)).fetchone()["price"]
        discount = 0.0
        with self.db:
            pk = self.db.execute(
                "SELECT * FROM packages WHERE customer_id=? AND service_id=? AND uses_left>0"
                " ORDER BY id LIMIT 1", (s["customer_id"], s["service_id"])).fetchone()
            if pk:  # แพ็กเกจตัดอัตโนมัติ
                discount = price
                self.db.execute("UPDATE packages SET uses_left=uses_left-1 WHERE id=?", (pk["id"],))
            elif voucher_code:
                v = self.db.execute(
                    "SELECT * FROM vouchers WHERE code=? AND customer_id=? AND used=0",
                    (voucher_code, s["customer_id"])).fetchone()
                if not v:
                    raise ValueError("Voucher ใช้ไม่ได้")
                discount = min(v["discount"], price)
                self.db.execute("UPDATE vouchers SET used=1 WHERE code=?", (voucher_code,))
            total = price - discount
            cur = self.db.execute(
                "INSERT INTO receipts(session_id,subtotal,discount,total,paid_by,ts)"
                " VALUES(?,?,?,?,?,?)", (session_id, price, discount, total, paid_by, ts))
            self.db.execute("UPDATE sessions SET status='billed' WHERE id=?", (session_id,))
        return cur.lastrowid

    def close_session(self, session_id, ts=None):
        ts = ts or date.today().isoformat()
        s = self.db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if s["status"] != "billed":
            raise ValueError("ต้องชำระเงินก่อนปิด Session")
        with self.db:
            self.db.execute("UPDATE sessions SET status='closed', closed_at=? WHERE id=?",
                            (ts, session_id))
            self.db.execute("UPDATE salon_tables SET status='free' WHERE id=?", (s["table_id"],))

    # ----- รายงานสำหรับ Admin -----
    def usage_by_staff(self, ym):
        """ใครเบิกอะไรไปเท่าไหร่ (ป้องกันการทุจริต)"""
        return [dict(r) for r in self.db.execute(
            "SELECT st.name staff, p.name product, SUM(-m.qty) qty, ROUND(SUM(-m.qty*m.unit_cost),2) cost"
            " FROM movements m JOIN staff st ON st.id=m.staff_id JOIN products p ON p.id=m.product_id"
            " WHERE m.type='use' AND m.ts LIKE ? GROUP BY st.name, p.name", (ym + "%",))]

    def session_profit(self, session_id):
        total = self.db.execute("SELECT total FROM receipts WHERE session_id=?",
                                (session_id,)).fetchone()["total"]
        cost = self.db.execute("SELECT COALESCE(SUM(-qty*unit_cost),0) c FROM movements"
                               " WHERE session_id=? AND type='use'", (session_id,)).fetchone()["c"]
        return {"received": total, "material_cost": round(cost, 2), "profit": round(total - cost, 2)}

    def sales_report(self, ym):
        rev = self.db.execute("SELECT COALESCE(SUM(total),0) FROM receipts WHERE ts LIKE ?",
                              (ym + "%",)).fetchone()[0]
        cogs = self.db.execute("SELECT COALESCE(SUM(-qty*unit_cost),0) FROM movements"
                               " WHERE type='use' AND ts LIKE ?", (ym + "%",)).fetchone()[0]
        waste = self.db.execute("SELECT COALESCE(SUM(-qty*unit_cost),0) FROM movements"
                                " WHERE type IN ('damage','expired') AND ts LIKE ?",
                                (ym + "%",)).fetchone()[0]
        return {"revenue": rev, "cogs": round(cogs, 2), "waste": round(waste, 2),
                "profit": round(rev - cogs - waste, 2)}


# =================== TESTS ===================
def run_tests():
    s = SalonSystem()
    shampoo = s.add_product("8801", "แชมพู A", "ml", 1000)
    treat = s.add_product("8802", "ทรีตเมนต์ B", "g", 500)
    color = s.add_product("8803", "สีผม C", "g", 100)
    svc = s.add_service("สระ+ทรีตเมนต์", 300, [(shampoo, 50), (treat, 20)])
    ann, bob = s.add_staff("แอน"), s.add_staff("บอบ")
    t1 = s.add_table("โต๊ะ 1")
    s.receive("8801", [(1, "2026-12-31"), (1, "2027-03-15")], 150, ts="2026-11-01")
    s.receive("8802", [(1, "2027-06-01")], 400, ts="2026-11-01")
    s.receive("8803", [(1, "2027-06-01")], 200, ts="2026-11-01")

    # 1) ลูกค้า + เตือนแพ้สารเคมี
    cid = s.register_customer("มาลี", "ใจดี", "0812345678", allergies="แพ้ PPD (สีย้อมผม)")
    found = s.search_customer("0812345678")
    assert found["allergy_warning"] == "แพ้ PPD (สีย้อมผม)"
    assert s.search_customer("0000000000") is None

    # 2) เปิด Session -> โต๊ะไม่ว่าง, เปิดซ้ำไม่ได้
    sess = s.open_session(ann, cid, t1, svc, ts="2026-11-10")
    assert s.db.execute("SELECT status FROM salon_tables WHERE id=?", (t1,)).fetchone()[0] == "in_service"
    try:
        s.open_session(bob, cid, t1, svc)
        assert False
    except TableBusy:
        pass

    # 3) เบิกตามสูตร + เบิกเพิ่ม -> ตัดสต็อก FEFO, บันทึกผู้เบิก
    s.use_formula(sess, ts="2026-11-10")
    s.use_product(sess, color, 15, ts="2026-11-10")      # เบิกนอกสูตร
    assert s.stock_of(shampoo) == 1950 and s.stock_of(treat) == 480 and s.stock_of(color) == 85
    who = s.db.execute("SELECT DISTINCT staff_id FROM movements WHERE type='use'").fetchall()
    assert [w[0] for w in who] == [ann]

    # 4) เบิกไม่พอ -> ไม่ตัดอะไรเลย
    try:
        s.use_product(sess, color, 999, ts="2026-11-10")
        assert False
    except InsufficientStock:
        assert s.stock_of(color) == 85

    # 5) ประวัติ + ใบเสร็จ + voucher
    s.add_history(sess, "ผมแห้งปลาย ใช้ทรีตเมนต์เข้มข้น", "b.jpg", "a.jpg")
    s.add_voucher("VIP50", cid, 50)
    s.bill(sess, "cash", voucher_code="VIP50", ts="2026-11-10")
    p = s.session_profit(sess)
    assert p["received"] == 250 and p["material_cost"] == round(7.5 + 16 + 30, 2)
    try:
        s.use_product(sess, shampoo, 10)               # ออกใบเสร็จแล้วเบิกเพิ่มไม่ได้
        assert False
    except ValueError:
        pass

    # 6) ปิด Session -> โต๊ะว่าง (ปิดก่อนจ่ายไม่ได้ ทดสอบกับ session ถัดไป)
    s.close_session(sess, ts="2026-11-10")
    assert s.db.execute("SELECT status FROM salon_tables WHERE id=?", (t1,)).fetchone()[0] == "free"

    # 7) แพ็กเกจ: ใช้อัตโนมัติ ยอดชำระ 0, สิทธิ์ลด 1
    s.add_package(cid, svc, 5)
    sess2 = s.open_session(bob, cid, t1, svc, ts="2026-11-12")
    try:
        s.close_session(sess2)
        assert False
    except ValueError:
        pass
    s.use_formula(sess2, ts="2026-11-12")
    s.bill(sess2, "package", ts="2026-11-12")
    assert s.db.execute("SELECT total FROM receipts WHERE session_id=?", (sess2,)).fetchone()[0] == 0
    assert s.db.execute("SELECT uses_left FROM packages").fetchone()[0] == 4
    s.close_session(sess2, ts="2026-11-12")

    # 8) รายงาน: ใครเบิกอะไร + กำไรรายเดือน
    print("เบิกตามพนักงาน:", s.usage_by_staff("2026-11"))
    r = s.sales_report("2026-11")
    print("รายงานเดือน:", r)
    assert r["revenue"] == 250 and r["cogs"] == round(53.5 + 23.5, 2)
    print("\n✅ ผ่านทุกเทสต์")


if __name__ == "__main__":
    run_tests()

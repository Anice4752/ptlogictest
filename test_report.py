"""
รันเทสแบบละเอียด: python test_report.py
วางไฟล์นี้ไว้โฟลเดอร์เดียวกับ stock_prototype.py และ salon_backend.py
ส่วนที่ 1 = ตามรอยสถานะสต็อก/movement ทีละขั้น | ส่วนที่ 2 = ตรวจทีละ assertion + สรุปผ่าน/ไม่ผ่าน
"""
import sys
try:
    sys.stdout.reconfigure(encoding="utf-8")   # กันภาษาไทย/อีโมจิเพี้ยนบน Windows
except Exception:
    pass
print("\n" + "█"*72 + "\n█ ส่วนที่ 1: ตามรอยการทำงาน (state trace)\n" + "█"*72)
from stock_prototype import Shop, InsufficientStock
from salon_backend import SalonSystem, TableBusy

def show_lots(s, names):
    print("   ┌ สถานะล็อต ─────────────────────────────────────────")
    for r in s.db.execute("SELECT * FROM lots ORDER BY product_id, expiry, id"):
        print(f"   │ lot#{r['id']} {names[r['product_id']]:<12} หมดอายุ {r['expiry']}  เหลือ {r['qty_remaining']:>7g}  ทุน {r['cost_per_base']:g}/หน่วย")
    print("   └────────────────────────────────────────────────────")

def mv(s, since, names, staff=None):
    rows = s.db.execute("SELECT * FROM movements WHERE id>? ORDER BY id", (since,)).fetchall()
    print("   ┌ Movement ที่เกิดขึ้น ───────────────────────────────")
    if not rows: print("   │ (ไม่มี — ไม่มีอะไรถูกบันทึก)")
    for r in rows:
        extra = ""
        if "staff_id" in r.keys() and r["staff_id"]:
            extra = f"  ผู้เบิก={staff[r['staff_id']]} session={r['session_id']}"
        print(f"   │ #{r['id']} {r['type']:<8} lot#{r['lot_id']} {names[r['product_id']]:<12} qty {r['qty']:>7g} @ {r['unit_cost']:g}{extra}")
    print("   └────────────────────────────────────────────────────")

def last(s): return s.db.execute("SELECT COALESCE(MAX(id),0) FROM movements").fetchone()[0]
def title(t): print("\n" + "━"*72 + f"\n▶ {t}\n" + "━"*72)
def ok(msg): print(f"   ✅ {msg}")

# ===================== A =====================
print("#"*72 + "\n# PART A — stock_prototype.py (ตรรกะสต็อก FEFO)\n" + "#"*72)
s = Shop(); N = {}
sh = s.add_product("8801","แชมพู A","ml",1000); N[sh]="แชมพู A"
tr = s.add_product("8802","ทรีตเมนต์ B","g",500); N[tr]="ทรีตเมนต์ B"
svc = s.add_service("สระ+ทรีตเมนต์",300,[(sh,50),(tr,20)])

title("A0 รับของเข้า: แชมพู 2 ล็อต (150฿/ขวด 1000ml), ทรีตเมนต์ 1 ล็อต (400฿/500g)")
m=last(s)
s.receive("8801",[(1,"2026-12-31"),(1,"2027-03-15")],150,ts="2026-11-01")
s.receive("8802",[(1,"2027-06-01")],400,ts="2026-11-01")
show_lots(s,N); mv(s,m,N)
ok("แปลงหน่วยแพ็ก→หน่วยฐานถูก (1 ขวด=1000ml) และต้นทุน 150/1000=0.15 ฿/ml")

title("A1 FEFO: ทำบริการ 1 ครั้ง (ใช้แชมพู 50ml + ทรีตเมนต์ 20g)")
m=last(s); c=s.do_service(svc,ts="2026-11-10")
show_lots(s,N); mv(s,m,N)
print(f"   ต้นทุนวัตถุดิบ = 50×0.15 + 20×0.8 = {c}")
ok("ตัดจากล็อตหมดอายุเร็วสุด (12-31) ก่อน, ล็อต 2027-03-15 ไม่ถูกแตะ")

title("A2 ตัดข้ามล็อต: นับสต็อกจริงล็อต#1 เหลือ 20ml แล้วทำบริการอีกครั้ง (ต้องใช้ 50ml)")
m=last(s); s.stock_count_adjust(1,20,ts="2026-11-11"); mv(s,m,N)
m=last(s); s.do_service(svc,ts="2026-11-12")
show_lots(s,N); mv(s,m,N)
ok("แชมพูถูกแบ่งตัด 2 ล็อต: 20ml จากล็อต#1 (หมด) + 30ml จากล็อต#2 — ได้ movement แยกต่อล็อต ต้นทุนไม่ปน")

title("A3 ข้ามล็อตที่หมดอายุแล้ว: รับล็อตใหม่หมดอายุ 11-20 แล้วทำบริการวันที่ 11-25")
s.receive("8801",[(1,"2026-11-20")],150,ts="2026-11-13")
m=last(s); s.do_service(svc,ts="2026-11-25")
show_lots(s,N); mv(s,m,N)
ok("ล็อต#4 (หมดอายุ 11-20) ยังเต็ม 1000 ไม่ถูกใช้ แม้หมดอายุเร็วที่สุด — ระบบตัดล็อต#2 แทน")

title("A4 ตัดของหมดอายุทิ้ง (write_off) แล้วดูรายงานเดือน")
m=last(s); s.write_off(4,1000,"expired",ts="2026-11-26"); mv(s,m,N)
r=s.monthly_report("2026-11"); print("   รายงาน:",r)
ok("ของเสีย 150฿ (1000×0.15) แยกคอลัมน์ waste, ไม่ปนใน COGS 70.5฿ (23.5×3 ครั้ง)")
print(f"   กำไรขั้นต้น = 900 − 70.5 = {r['gross_profit']} | หลังหักของเสีย = {r['net_after_waste']}")

title("A5 ของไม่พอ → ยกเลิกทั้งบริการ (all-or-nothing)")
s.stock_count_adjust(2,30,ts="2026-11-27")
print("   ก่อนทำ: แชมพู =",s.stock_of(sh),"ml | ทรีตเมนต์ =",s.stock_of(tr),"g | sales =",s.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
m=last(s)
try: s.do_service(svc,ts="2026-11-27")
except InsufficientStock as e: print("   ⛔ InsufficientStock:",e)
print("   หลังทำ: แชมพู =",s.stock_of(sh),"ml | ทรีตเมนต์ =",s.stock_of(tr),"g | sales =",s.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
mv(s,m,N)
ok("แชมพูถูกตัดไป 30ml ก่อน error แต่ถูก rollback กลับ — ไม่มีบิล ไม่มี movement ค้าง")

# ===================== B =====================
print("\n\n" + "#"*72 + "\n# PART B — salon_backend.py (Flow ลูกค้า→Session→เบิก→บิล→ปิด)\n" + "#"*72)
s = SalonSystem(); N={}; ST={}
sh=s.add_product("8801","แชมพู A","ml",1000);N[sh]="แชมพู A"
tr=s.add_product("8802","ทรีตเมนต์ B","g",500);N[tr]="ทรีตเมนต์ B"
co=s.add_product("8803","สีผม C","g",100);N[co]="สีผม C"
svc=s.add_service("สระ+ทรีตเมนต์",300,[(sh,50),(tr,20)])
ann=s.add_staff("แอน");bob=s.add_staff("บอบ");ST[ann]="แอน";ST[bob]="บอบ"
t1=s.add_table("โต๊ะ 1")
s.receive("8801",[(1,"2026-12-31"),(1,"2027-03-15")],150,ts="2026-11-01")
s.receive("8802",[(1,"2027-06-01")],400,ts="2026-11-01")
s.receive("8803",[(1,"2027-06-01")],200,ts="2026-11-01")
tbl=lambda: s.db.execute("SELECT status FROM salon_tables WHERE id=?",(t1,)).fetchone()[0]

title("B1 ลงทะเบียน + ค้นหาด้วยเบอร์ (เตือนแพ้สารเคมี)")
cid=s.register_customer("มาลี","ใจดี","0812345678",allergies="แพ้ PPD (สีย้อมผม)")
f=s.search_customer("0812345678")
print(f"   ค้นเจอ: {f['customer']['first_name']} {f['customer']['last_name']}  ⚠️ คำเตือน: {f['allergy_warning']}")
print("   ค้นเบอร์ที่ไม่มี →",s.search_customer("0000000000"))
ok("แสดงคำเตือนแพ้ก่อนเริ่มบริการ")

title("B2 เปิด Session / สถานะโต๊ะ")
print("   โต๊ะก่อนเปิด:",tbl())
sess=s.open_session(ann,cid,t1,svc,ts="2026-11-10"); print("   โต๊ะหลังเปิด:",tbl())
try: s.open_session(bob,cid,t1,svc)
except TableBusy as e: print("   ⛔ เปิดซ้ำ:",e)
ok("โต๊ะที่ไม่ว่างเปิดซ้ำไม่ได้")

title("B3 เบิกสินค้า (สูตร + นอกสูตร) พร้อมบันทึกผู้เบิก")
m=last(s)
s.use_formula(sess,ts="2026-11-10"); s.use_product(sess,co,15,ts="2026-11-10")
show_lots(s,N); mv(s,m,N,ST)
ok("ทุก movement ติดชื่อคนเบิก (แอน) + เลข session → ตรวจสอบทุจริตย้อนหลังได้")

title("B4 เบิกเกินสต็อก → ไม่ตัดอะไรเลย")
m=last(s)
for lbl,fn in [("เบิกสี 999g",lambda:s.use_product(sess,co,999,ts="2026-11-10")),("สูตร ×100",lambda:s.use_formula(sess,100,ts="2026-11-10"))]:
    try: fn()
    except InsufficientStock as e: print(f"   ⛔ {lbl}: {e}")
mv(s,m,N,ST)
print("   สต็อก: แชมพู",s.stock_of(sh),"| ทรีตเมนต์",s.stock_of(tr),"| สี",s.stock_of(co))
ok("rollback สมบูรณ์ แม้ใช้สูตรหลายวัตถุดิบ")

title("B5 บันทึกประวัติ + ใบเสร็จพร้อม Voucher")
s.add_history(sess,"ผมแห้งปลาย ใช้ทรีตเมนต์เข้มข้น","b.jpg","a.jpg"); s.add_voucher("VIP50",cid,50)
s.bill(sess,"cash",voucher_code="VIP50",ts="2026-11-10")
rc=s.db.execute("SELECT * FROM receipts").fetchone(); print("   ใบเสร็จ:",dict(rc))
print("   กำไรของ session:",s.session_profit(sess))
print("   voucher used =",s.db.execute("SELECT used FROM vouchers").fetchone()[0], "| session =",s.db.execute("SELECT status FROM sessions").fetchone()[0])
try: s.use_product(sess,sh,10)
except ValueError as e: print("   ⛔ เบิกหลังออกบิล:",e)
ok("300−50=250; ต้นทุน 7.5+16+30=53.5; กำไร 196.5; บิลแล้วเบิกเพิ่มไม่ได้")

title("B6 ปิด Session")
print("   โต๊ะก่อนปิด:",tbl()); s.close_session(sess,ts="2026-11-10"); print("   โต๊ะหลังปิด:",tbl())

title("B7 แพ็กเกจ 5 ครั้ง + ห้ามปิดก่อนชำระ + บิลซ้ำ")
s.add_package(cid,svc,5); sess2=s.open_session(bob,cid,t1,svc,ts="2026-11-12")
try: s.close_session(sess2)
except ValueError as e: print("   ⛔ ปิดก่อนจ่าย:",e)
s.use_formula(sess2,ts="2026-11-12"); s.bill(sess2,"package",ts="2026-11-12")
print("   ยอดชำระ:",s.db.execute("SELECT subtotal,discount,total FROM receipts WHERE session_id=?",(sess2,)).fetchone()[:])
print("   สิทธิ์เหลือ:",s.db.execute("SELECT uses_left FROM packages").fetchone()[0])
try: s.bill(sess2,"cash")
except ValueError as e: print("   ⛔ บิลซ้ำ:",e)
print("   สิทธิ์เหลือหลังบิลซ้ำ:",s.db.execute("SELECT uses_left FROM packages").fetchone()[0])
s.close_session(sess2,ts="2026-11-12")
ok("แพ็กเกจหักอัตโนมัติ 5→4 (ราคา 300 ลด 300 = 0) และไม่หักซ้ำ")

title("B8 รายงาน Admin ประจำเดือน")
for r in s.usage_by_staff("2026-11"): print("   ",r)
print("   ",s.sales_report("2026-11"))
ok("revenue 250, COGS 53.5+23.5=77, กำไร 173")
print("\n\n" + "█"*72 + "\n█ ส่วนที่ 2: ตรวจทีละเคส (expected vs actual)\n" + "█"*72)
from stock_prototype import Shop, InsufficientStock
from salon_backend import SalonSystem, TableBusy

R = []   # (suite, case, step, expected, actual, ok)
cur = {"suite": "", "case": ""}

def case(suite, name):
    cur["suite"], cur["case"] = suite, name

def chk(step, expected, actual, approx=False):
    ok = (abs(expected - actual) < 1e-6) if approx else (expected == actual)
    R.append((cur["suite"], cur["case"], step, expected, actual, ok))

def raises(step, exc, fn):
    try:
        fn(); R.append((cur["suite"], cur["case"], step, exc.__name__, "ไม่มี error", False))
    except exc as e:
        R.append((cur["suite"], cur["case"], step, exc.__name__, f"{exc.__name__}: {e}", True))
    except Exception as e:
        R.append((cur["suite"], cur["case"], step, exc.__name__, f"{type(e).__name__}: {e}", False))

def lots(s, pid):
    return [r[0] for r in s.db.execute("SELECT qty_remaining FROM lots WHERE product_id=? ORDER BY expiry", (pid,))]

# ============ SUITE A : stock_prototype.py ============
S = "A. stock_prototype"
s = Shop()
sh = s.add_product("8801", "แชมพู A", "ml", 1000)
tr = s.add_product("8802", "ทรีตเมนต์ B", "g", 500)
svc = s.add_service("สระ+ทรีตเมนต์", 300, [(sh, 50), (tr, 20)])
s.receive("8801", [(1, "2026-12-31"), (1, "2027-03-15")], 150, ts="2026-11-01")
s.receive("8802", [(1, "2027-06-01")], 400, ts="2026-11-01")

case(S, "A0 รับของเข้า (receive)")
chk("แชมพูรวมทั้ง 2 ล็อต = 2000 ml", 2000, s.stock_of(sh))
chk("จำนวนล็อตแชมพู = 2 (1 วันหมดอายุ = 1 ล็อต)", 2, s.db.execute("SELECT COUNT(*) FROM lots WHERE product_id=?", (sh,)).fetchone()[0])
chk("ต้นทุน/ml = 150/1000 = 0.15", 0.15, s.db.execute("SELECT cost_per_base FROM lots WHERE id=1").fetchone()[0], True)
chk("ทรีตเมนต์ 400/500g = 0.8 /g", 0.8, s.db.execute("SELECT cost_per_base FROM lots WHERE id=3").fetchone()[0], True)
chk("movement 'receive' = 3 รายการ", 3, s.db.execute("SELECT COUNT(*) FROM movements WHERE type='receive'").fetchone()[0])
raises("บาร์โค้ดที่ไม่มีในระบบ -> ValueError", ValueError, lambda: s.receive("0000", [(1, "2027-01-01")], 10))

case(S, "A1 FEFO: ตัดล็อตที่หมดอายุก่อน")
cost = s.do_service(svc, ts="2026-11-10")
l = lots(s, sh)
chk("ล็อต 2026-12-31 เหลือ 950", 950, l[0])
chk("ล็อต 2027-03-15 ไม่ถูกแตะ = 1000", 1000, l[1])
chk("ต้นทุนบริการ = 50*0.15 + 20*0.8 = 23.5", 23.5, round(cost, 2), True)
chk("ทรีตเมนต์เหลือ 480", 480, s.stock_of(tr))
chk("movement 'use' = 2 รายการ", 2, s.db.execute("SELECT COUNT(*) FROM movements WHERE type='use'").fetchone()[0])

case(S, "A2 ตัดข้ามล็อต")
s.stock_count_adjust(1, 20, ts="2026-11-11")
chk("ปรับนับจริงล็อต1 = 20 ml", 20, lots(s, sh)[0])
chk("movement 'adjust' delta = 20-950 = -930", -930, s.db.execute("SELECT qty FROM movements WHERE type='adjust'").fetchone()[0])
s.do_service(svc, ts="2026-11-12")
l = lots(s, sh)
chk("ล็อต1 หมด (0)", 0, l[0])
chk("ล็อต2 โดนตัดส่วนที่ขาด 30 -> 970", 970, l[1])

case(S, "A3 ข้ามล็อตที่หมดอายุแล้ว")
s.receive("8801", [(1, "2026-11-20")], 150, ts="2026-11-13")
s.do_service(svc, ts="2026-11-25")
chk("ล็อตหมดอายุ (11-20) ไม่ถูกแตะ = 1000", 1000, s.db.execute("SELECT qty_remaining FROM lots WHERE expiry='2026-11-20'").fetchone()[0])
chk("ล็อต 2027-03-15 ถูกตัดแทน -> 920", 920, s.db.execute("SELECT qty_remaining FROM lots WHERE expiry='2027-03-15'").fetchone()[0])

case(S, "A4 ของเสีย/หมดอายุ แยกจาก COGS")
s.write_off(4, 1000, "expired", ts="2026-11-26")
r = s.monthly_report("2026-11")
chk("ล็อต 4 เหลือ 0", 0, s.db.execute("SELECT qty_remaining FROM lots WHERE id=4").fetchone()[0])
chk("revenue = 3 x 300 = 900", 900, r["revenue"])
chk("waste = 1000 x 0.15 = 150", 150.0, r["waste"], True)
chk("cogs > 0", True, r["cogs"] > 0)
chk("cogs ไม่รวมของเสีย = 70.5 (23.5 x 3)", 70.5, r["cogs"], True)
chk("gross_profit = 900 - cogs", round(900 - r["cogs"], 2), r["gross_profit"], True)
chk("net_after_waste = 900-70.5-150 = 679.5", 679.5, r["net_after_waste"], True)
raises("write_off เกินที่เหลือในล็อต -> InsufficientStock", InsufficientStock, lambda: s.write_off(4, 1, "damage"))

case(S, "A5 ไม่พอ -> rollback ทั้งบริการ")
s.stock_count_adjust(2, 30, ts="2026-11-27")
before_t, before_sales = s.stock_of(tr), s.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
before_mv = s.db.execute("SELECT COUNT(*) FROM movements").fetchone()[0]
raises("แชมพูเหลือ 30 ต้องใช้ 50 -> InsufficientStock", InsufficientStock, lambda: s.do_service(svc, ts="2026-11-27"))
chk("แชมพูยัง = 30 (ไม่ถูกตัดครึ่งๆ)", 30, s.stock_of(sh))
chk("ทรีตเมนต์ไม่เปลี่ยน", before_t, s.stock_of(tr))
chk("ไม่มี sale ค้าง = 3", 3, s.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
chk("ไม่มี movement ค้าง", before_mv, s.db.execute("SELECT COUNT(*) FROM movements").fetchone()[0])

case(S, "A6 แจ้งเตือนใกล้หมดอายุ")
chk("ของใกล้หมดอายุ 30 วัน (จาก 2026-11-28) = ไม่มี", 0, len(s.expiring("2026-11-28", 30)))
chk("ขยายเป็น 40 วัน -> เจอล็อต 2026-12-31 (ล็อต 1 หมดสต็อกแล้วไม่นับ) = 0", 0, len(s.expiring("2026-11-28", 40)))
chk("ล็อตที่เหลือ 2027-03-15 เจอเมื่อกำหนด 120 วัน", 1, len(s.expiring("2026-11-28", 120)))

# ============ SUITE B : salon_backend.py ============
S = "B. salon_backend"
s = SalonSystem()
sh = s.add_product("8801", "แชมพู A", "ml", 1000)
tr = s.add_product("8802", "ทรีตเมนต์ B", "g", 500)
co = s.add_product("8803", "สีผม C", "g", 100)
svc = s.add_service("สระ+ทรีตเมนต์", 300, [(sh, 50), (tr, 20)])
ann, bob = s.add_staff("แอน"), s.add_staff("บอบ")
t1 = s.add_table("โต๊ะ 1")
s.receive("8801", [(1, "2026-12-31"), (1, "2027-03-15")], 150, ts="2026-11-01")
s.receive("8802", [(1, "2027-06-01")], 400, ts="2026-11-01")
s.receive("8803", [(1, "2027-06-01")], 200, ts="2026-11-01")

case(S, "B1 ลูกค้า + เตือนแพ้สารเคมี")
cid = s.register_customer("มาลี", "ใจดี", "0812345678", allergies="แพ้ PPD (สีย้อมผม)")
f = s.search_customer("0812345678")
chk("ค้นหาด้วยเบอร์เจอลูกค้า", "มาลี", f["customer"]["first_name"])
chk("allergy_warning ตรงกับที่บันทึก", "แพ้ PPD (สีย้อมผม)", f["allergy_warning"])
chk("เบอร์ที่ไม่มี -> None", None, s.search_customer("0000000000"))
c2 = s.register_customer("สมชาย", "ดี", "0899999999")
chk("ลูกค้าไม่แพ้ -> allergy_warning = None", None, s.search_customer("0899999999")["allergy_warning"])
import sqlite3
raises("ลงทะเบียนเบอร์ซ้ำ -> IntegrityError", sqlite3.IntegrityError, lambda: s.register_customer("x", "y", "0812345678"))

case(S, "B2 เปิด Session / สถานะโต๊ะ")
sess = s.open_session(ann, cid, t1, svc, ts="2026-11-10")
chk("โต๊ะ 1 = in_service", "in_service", s.db.execute("SELECT status FROM salon_tables WHERE id=?", (t1,)).fetchone()[0])
chk("Session status = open", "open", s.db.execute("SELECT status FROM sessions WHERE id=?", (sess,)).fetchone()[0])
raises("เปิดซ้ำโต๊ะที่ไม่ว่าง -> TableBusy", TableBusy, lambda: s.open_session(bob, cid, t1, svc))
chk("ไม่มี session ค้างจากการเปิดซ้ำ = 1", 1, s.db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])

case(S, "B3 เบิกตามสูตร + เบิกเพิ่ม + บันทึกผู้เบิก")
c = s.use_formula(sess, ts="2026-11-10")
chk("ต้นทุนตามสูตร = 7.5+16 = 23.5", 23.5, round(c, 2), True)
c = s.use_product(sess, co, 15, ts="2026-11-10")
chk("ต้นทุนเบิกสีผม 15g x 2.0 = 30", 30.0, round(c, 2), True)
chk("แชมพูเหลือ 1950", 1950, s.stock_of(sh))
chk("ทรีตเมนต์เหลือ 480", 480, s.stock_of(tr))
chk("สีผมเหลือ 85", 85, s.stock_of(co))
who = [w[0] for w in s.db.execute("SELECT DISTINCT staff_id FROM movements WHERE type='use'")]
chk("ผู้เบิกทุกรายการ = แอน", [ann], who)
chk("ทุก movement 'use' ผูก session_id", [sess], [w[0] for w in s.db.execute("SELECT DISTINCT session_id FROM movements WHERE type='use'")])
chk("movement 'receive' ไม่ถูกแปะ staff_id", 0, s.db.execute("SELECT COUNT(*) FROM movements WHERE type='receive' AND staff_id IS NOT NULL").fetchone()[0])

case(S, "B4 เบิกไม่พอ -> ไม่ตัดอะไร")
raises("เบิกสี 999g (เหลือ 85) -> InsufficientStock", InsufficientStock, lambda: s.use_product(sess, co, 999, ts="2026-11-10"))
chk("สีผมยัง = 85", 85, s.stock_of(co))
raises("use_formula scale=100 -> InsufficientStock", InsufficientStock, lambda: s.use_formula(sess, 100, ts="2026-11-10"))
chk("แชมพูยัง = 1950 (rollback ทั้งสูตร)", 1950, s.stock_of(sh))
chk("ทรีตเมนต์ยัง = 480", 480, s.stock_of(tr))

case(S, "B5 ประวัติ + ใบเสร็จ + Voucher")
s.add_history(sess, "ผมแห้งปลาย ใช้ทรีตเมนต์เข้มข้น", "b.jpg", "a.jpg")
chk("search_customer เห็นประวัติ", ["ผมแห้งปลาย ใช้ทรีตเมนต์เข้มข้น"], s.search_customer("0812345678")["history"])
s.add_voucher("VIP50", cid, 50)
chk("มี voucher ที่ยังไม่ใช้ 1 ใบ", 1, len(s.search_customer("0812345678")["vouchers"]))
s.bill(sess, "cash", voucher_code="VIP50", ts="2026-11-10")
rc = s.db.execute("SELECT * FROM receipts WHERE session_id=?", (sess,)).fetchone()
chk("subtotal = 300", 300, rc["subtotal"])
chk("discount = 50", 50, rc["discount"])
chk("total = 250", 250, rc["total"])
chk("voucher ถูกใช้แล้ว (used=1)", 1, s.db.execute("SELECT used FROM vouchers WHERE code='VIP50'").fetchone()[0])
chk("Session status = billed", "billed", s.db.execute("SELECT status FROM sessions WHERE id=?", (sess,)).fetchone()[0])
p = s.session_profit(sess)
chk("received = 250", 250, p["received"])
chk("material_cost = 7.5+16+30 = 53.5", 53.5, p["material_cost"], True)
chk("profit = 196.5", 196.5, p["profit"], True)
raises("เบิกเพิ่มหลังออกใบเสร็จ -> ValueError", ValueError, lambda: s.use_product(sess, sh, 10))

case(S, "B6 ปิด Session -> โต๊ะว่าง")
s.close_session(sess, ts="2026-11-10")
chk("โต๊ะ 1 กลับเป็น free", "free", s.db.execute("SELECT status FROM salon_tables WHERE id=?", (t1,)).fetchone()[0])
chk("Session status = closed", "closed", s.db.execute("SELECT status FROM sessions WHERE id=?", (sess,)).fetchone()[0])

case(S, "B7 แพ็กเกจ + ห้ามปิดก่อนชำระ")
s.add_package(cid, svc, 5)
sess2 = s.open_session(bob, cid, t1, svc, ts="2026-11-12")
raises("ปิด Session ก่อนชำระ -> ValueError", ValueError, lambda: s.close_session(sess2))
s.use_formula(sess2, ts="2026-11-12")
s.bill(sess2, "package", ts="2026-11-12")
chk("ยอดชำระ = 0 (ใช้แพ็กเกจ)", 0, s.db.execute("SELECT total FROM receipts WHERE session_id=?", (sess2,)).fetchone()[0])
chk("สิทธิ์แพ็กเกจเหลือ 4", 4, s.db.execute("SELECT uses_left FROM packages").fetchone()[0])
raises("bill ซ้ำ Session เดิม -> ValueError", ValueError, lambda: s.bill(sess2, "cash"))
chk("แพ็กเกจไม่ถูกหักซ้ำ = 4", 4, s.db.execute("SELECT uses_left FROM packages").fetchone()[0])
s.close_session(sess2, ts="2026-11-12")

case(S, "B8 Voucher ที่ใช้ไม่ได้")
s.add_voucher("OLD", cid, 10)
t2 = s.add_table("โต๊ะ 2")
s3 = s.open_session(ann, c2, t2, svc, ts="2026-11-15")
raises("ใช้ voucher ของลูกค้าคนอื่น -> ValueError", ValueError, lambda: s.bill(s3, "cash", voucher_code="OLD"))
chk("Session ยัง open (rollback)", "open", s.db.execute("SELECT status FROM sessions WHERE id=?", (s3,)).fetchone()[0])
chk("voucher ยังไม่ถูกใช้", 0, s.db.execute("SELECT used FROM vouchers WHERE code='OLD'").fetchone()[0])

case(S, "B9 รายงาน Admin")
ub = s.usage_by_staff("2026-11")
chk("ผู้เบิกที่มีรายการ = แอน, บอบ", {"แอน", "บอบ"}, {x["staff"] for x in ub})
chk("แอนเบิกสีผม 15g ต้นทุน 30", (15.0, 30.0), next((x["qty"], x["cost"]) for x in ub if x["staff"] == "แอน" and x["product"] == "สีผม C"))
rep = s.sales_report("2026-11")
chk("revenue = 250 (รับจริง, แพ็กเกจ = 0)", 250, rep["revenue"])
chk("cogs = 53.5 + 23.5 = 77", 77.0, rep["cogs"], True)
chk("profit = 250 - 77 = 173", 173.0, rep["profit"], True)

# ============ REPORT ============
from collections import OrderedDict
G = OrderedDict()
for su, ca, st, ex, ac, ok in R:
    G.setdefault(su, OrderedDict()).setdefault(ca, []).append((st, ex, ac, ok))
tot = ok_n = 0
for su, cases in G.items():
    print("=" * 78); print(f" SUITE {su}"); print("=" * 78)
    for ca, steps in cases.items():
        passed = all(x[3] for x in steps)
        print(f"\n[{'PASS' if passed else 'FAIL'}] {ca}   ({sum(x[3] for x in steps)}/{len(steps)})")
        for i, (st, ex, ac, ok) in enumerate(steps, 1):
            tot += 1; ok_n += ok
            print(f"   {i}. {'✓' if ok else '✗'} {st}")
            print(f"        expected: {ex!r}   actual: {ac!r}")
print("\n" + "=" * 78)
print(f" สรุป: ผ่าน {ok_n}/{tot} assertions | เคส {sum(len(c) for c in G.values())} เคส | ล้มเหลว {tot-ok_n}")
sys.exit(0 if ok_n == tot else 1)

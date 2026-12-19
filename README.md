# UtopiaFarmAI

## ติดตั้งและสั่งงาน (Termux)

```
cd ~/UtopiaFarmAI && git pull && bash setup.sh
bots            # เมนูเลือกรัน: ขุดแร่ / ตกปลา / เรดาร์ / บันทึก / หยุด / อัปเดต
bots-agent      # เปิดตัวรับคำสั่งจาก Claude (ผ่านสาขา ctl-cmd) ค้างไว้ใน tmux
```

คำสั่งตรง: `python ctl.py start mine --pos 6310,14142` · `python ctl.py stop all` · `python ctl.py status`
ตัวรับคำสั่งรันได้เฉพาะ start/stop/status/update กับตัวเลือกที่กำหนดใน `ctl.py` (ไม่มีเชลล์อิสระ)

## บอทตัดไม้ (Apple Tree)

```
cd ~/UtopiaFarmAI && git stash && git pull && python tree_loop.py run
```

ใช้ระบบเดียวกับ `rock_loop.py` (หา → เดิน → ตี → Pick All) แต่หา "ลำต้นไม้" แทนหิน (สีลำต้นแยกเช้า-เย็น/กลางวัน/กลางคืนใน `TREE_PROF`),
ขวานอยู่ช่องที่ 3 ของแถบล่าง (`pickaxe_slot`), อาหารช่อง 2. ภาพต้นไม้ตัวอย่างอยู่ที่ `icons/trees/apple_<ช่วงเวลา>_NN.png`

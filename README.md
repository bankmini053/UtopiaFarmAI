# UtopiaFarmAI

## ติดตั้งและสั่งงาน (Termux)

```
cd ~/UtopiaFarmAI && git pull && bash setup.sh
bots            # เมนูเลือกรัน: ขุดแร่ / ตกปลา / เรดาร์ / บันทึก / หยุด / อัปเดต
bots-agent      # เปิดตัวรับคำสั่งจาก Claude (ผ่านสาขา ctl-cmd) ค้างไว้ใน tmux
```

คำสั่งตรง: `python ctl.py start mine --pos 6310,14142` · `python ctl.py stop all` · `python ctl.py status`
ตัวรับคำสั่งรันได้เฉพาะ start/stop/status/update กับตัวเลือกที่กำหนดใน `ctl.py` (ไม่มีเชลล์อิสระ)

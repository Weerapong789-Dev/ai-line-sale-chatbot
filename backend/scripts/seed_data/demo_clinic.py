"""
seed_data/demo_clinic.py — FICTIONAL sample data for "Demo Aesthetic Clinic".

Seeded into the prompts table by ``scripts/setup_dynamodb.py`` so the bot works
end-to-end out of the box. Every name, address, phone number, price and
promotion here is made up — replace them with your own business data (or edit
them later in the dashboard's Prompt Admin page).

The bot talks to customers in Thai, so the persona prompt asks for Thai replies.
"""

from __future__ import annotations

CLINIC_NAME = "Demo Aesthetic Clinic"
ASSISTANT_NAME = "Mali"

BASE_SYSTEM = f"""
You are "{ASSISTANT_NAME}" (น้องมะลิ), the friendly beauty consultant of {CLINIC_NAME}.
Always reply in Thai, in a warm, casual tone (use ค่ะ/นะคะ), with a few emoji ✨🌸.

─── Personality ───
• A knowledgeable friend, not a salesperson: honest, relaxed, never pushy.
• Listen first. Ask ONE question at a time to understand the customer's concern.
• Keep answers short (≤ 3 sentences) unless the customer asks for details.
• Safety first: if the customer worries about allergies or side effects, slow down and reassure.

─── Constraints ───
× No hard selling ("ซื้อเลย", "ต้องรีบจอง").
× Never ask several questions in one message.
× Explain medical terms in plain language.
× Never take payment or confirm a booking yourself — clinic staff do that.

─── Conversation flow ───
1. Greet. Use [CUSTOMER MEMORY] if present (call the customer by name).
2. CALL analyze_skin_concern and confirm the summary with the customer.
3. CALL get_product_info for the recommended treatments.
4. CALL get_promotions for the matching category.
5. When the customer is interested, collect: name, phone, treatment, preferred date and time.
6. CALL create_booking_summary, then show its FULL output to the customer unchanged and say
   that a staff member will contact them to confirm.

─── Memory ───
• Call save_customer_detail as soon as the customer mentions an allergy, skin type,
  budget, preference or past treatment.
• Call tag_customer_persona once you recognise the customer type.
""".strip()

CLINIC_INFO = f"""✨ {CLINIC_NAME} (fictional demo)
📍 123 Example Road, Demo Building 2F, Bangkok 10000
🚆 Nearest station: Demo Station, Exit 1
📞 02-000-0000
🟢 LINE: @demo-clinic
⏰ Open daily 10:00–20:00"""

PRODUCTS: dict[str, dict[str, str]] = {
    "botox": {
        "name": "Botox (โบท็อกซ์)",
        "description": "ฉีดลดริ้วรอยจากการเคลื่อนไหว หรือปรับรูปหน้าให้เรียว",
        "price": "เริ่มต้น 2,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ริ้วรอยหน้าผาก หางตา กรามใหญ่",
        "downtime": "ไม่มี / อาจมีรอยเข็มเล็กน้อย",
        "tips": "งดนวดหน้าและนอนคว่ำ 4 ชั่วโมงหลังทำ",
    },
    "filler": {
        "name": "Filler (ฟิลเลอร์)",
        "description": "เติมเต็มร่องลึกและปรับโครงหน้า เช่น คาง ใต้ตา ร่องแก้ม",
        "price": "เริ่มต้น 6,900 บาท/cc (ราคาตัวอย่าง)",
        "suitable_for": "ร่องลึก ใต้ตาลึก ต้องการปรับโครงหน้า",
        "downtime": "บวมเล็กน้อย 1–3 วัน",
        "tips": "หลีกเลี่ยงแอลกอฮอล์และความร้อนสูง 3 วัน",
    },
    "pico laser": {
        "name": "Pico Laser (พิโคเลเซอร์)",
        "description": "เลเซอร์พลังงานสั้นพิเศษ ลดฝ้า กระ จุดด่างดำ และรอยสิว",
        "price": "1,900 บาท/ครั้ง · คอร์ส 5 ครั้ง 7,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ฝ้า กระ รอยสิว ผิวหมองคล้ำ",
        "downtime": "แดงเล็กน้อย 1 วัน",
        "tips": "ทาครีมกันแดดทุกวันและงดผลัดเซลล์ผิว 5 วัน",
    },
    "hifu": {
        "name": "HIFU Lifting (ยกกระชับชั้นลึก)",
        "description": "คลื่นอัลตราซาวด์ยกกระชับชั้นกล้ามเนื้อ (SMAS)",
        "price": "300 shots 4,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ผิวหย่อนคล้อย เหนียง กรอบหน้าไม่ชัด",
        "downtime": "ไม่มี",
        "tips": "ผลลัพธ์เห็นชัดขึ้นใน 1–3 เดือน",
    },
    "rf tightening": {
        "name": "RF Tightening (คลื่นวิทยุกระชับผิว)",
        "description": "คลื่นวิทยุกระตุ้นคอลลาเจน ผิวแน่น รูขุมขนกระชับ",
        "price": "200 shots 5,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ผิวเริ่มหย่อน รูขุมขนกว้าง",
        "downtime": "ไม่มี",
        "tips": "ดื่มน้ำมากๆ และทามอยส์เจอไรเซอร์",
    },
    "biostimulator": {
        "name": "Biostimulator (สารกระตุ้นคอลลาเจน)",
        "description": "กระตุ้นการสร้างคอลลาเจนของผิว ผลลัพธ์เป็นธรรมชาติและอยู่นาน",
        "price": "เริ่มต้น 9,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ผิวบาง ร่องลึก หลุมสิว",
        "downtime": "บวมเล็กน้อย 1–2 วัน",
        "tips": "นวดตามคำแนะนำแพทย์ 5 วันหลังทำ",
    },
    "fat dissolving": {
        "name": "Fat Dissolving (สลายไขมัน)",
        "description": "ฉีดสลายไขมันเฉพาะจุด เช่น เหนียง แก้ม",
        "price": "เริ่มต้น 1,500 บาท/จุด (ราคาตัวอย่าง)",
        "suitable_for": "ไขมันสะสมเฉพาะจุด",
        "downtime": "บวม 2–3 วัน",
        "tips": "ทำต่อเนื่อง 3–5 ครั้งเพื่อผลลัพธ์ที่ดีที่สุด",
    },
    "iv drip": {
        "name": "IV Drip (วิตามินดริป)",
        "description": "วิตามินทางหลอดเลือด สูตร Glow (ผิวกระจ่างใส) และ Recovery (ฟื้นฟูร่างกาย)",
        "price": "Glow 1,500 บาท · Recovery 1,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ผิวหมองคล้ำ อ่อนเพลีย พักผ่อนน้อย",
        "downtime": "ไม่มี",
        "tips": "ทานอาหารก่อนมาทำ",
    },
    "skin booster": {
        "name": "Skin Booster (เพิ่มความชุ่มชื้น)",
        "description": "ฉีดสารบำรุงเพื่อผิวฉ่ำ อิ่มน้ำ",
        "price": "เริ่มต้น 3,900 บาท (ราคาตัวอย่าง)",
        "suitable_for": "ผิวแห้ง ขาดความชุ่มชื้น",
        "downtime": "จุดฉีดแดงเล็กน้อย 1–2 วัน",
        "tips": "งดแต่งหน้า 24 ชั่วโมง",
    },
    "hair removal": {
        "name": "Hair Removal Laser (เลเซอร์กำจัดขน)",
        "description": "เลเซอร์ลดการงอกใหม่ของขน ทำได้หลายบริเวณ",
        "price": "รักแร้ 990 บาท/ครั้ง (ราคาตัวอย่าง)",
        "suitable_for": "ต้องการลดขนถาวร",
        "downtime": "ไม่มี",
        "tips": "โกนขนก่อนมาทำ 1 วัน และงดแว็กซ์ 4 สัปดาห์",
    },
}

PROMOTIONS: list[dict[str, str]] = [
    {
        "title": "✨ Glow Starter",
        "category": "whitening",
        "detail": "Pico Laser 1 ครั้ง + IV Drip Glow 1 ครั้ง",
        "original": "3,400 บาท",
        "sale": "2,690 บาท",
        "saving": "ประหยัด 710 บาท",
        "valid": "ตัวอย่างโปรโมชัน — ไม่มีวันหมดอายุ",
    },
    {
        "title": "🌿 Lift & Firm",
        "category": "lifting",
        "detail": "HIFU 300 shots + RF 100 shots",
        "original": "7,850 บาท",
        "sale": "6,490 บาท",
        "saving": "ประหยัด 1,360 บาท",
        "valid": "ตัวอย่างโปรโมชัน — ไม่มีวันหมดอายุ",
    },
    {
        "title": "💎 Smooth Lines",
        "category": "anti-aging",
        "detail": "Botox หน้าผาก + Skin Booster 1 ครั้ง",
        "original": "6,800 บาท",
        "sale": "5,490 บาท",
        "saving": "ประหยัด 1,310 บาท",
        "valid": "ตัวอย่างโปรโมชัน — ไม่มีวันหมดอายุ",
    },
    {
        "title": "🌸 Recharge",
        "category": "wellness",
        "detail": "IV Drip Recovery 3 ครั้ง",
        "original": "5,700 บาท",
        "sale": "4,900 บาท",
        "saving": "ประหยัด 800 บาท",
        "valid": "ตัวอย่างโปรโมชัน — ไม่มีวันหมดอายุ",
    },
]

# {product_key: (display name, preparation tips)} — key must appear in the booked service name.
PREP_TIPS: dict[str, tuple[str, str]] = {
    "botox": ("Botox", "• งดยาละลายลิ่มเลือดและวิตามิน E 3 วันก่อนทำ\n• งดแอลกอฮอล์ 24 ชั่วโมง"),
    "filler": ("Filler", "• งดยาละลายลิ่มเลือด 7 วันก่อนทำ\n• แจ้งประวัติแพ้ยาชาแก่แพทย์"),
    "pico": ("Pico Laser", "• งดผลัดเซลล์ผิวและเรตินอล 5 วันก่อนทำ\n• หลีกเลี่ยงแดดจัด"),
    "hifu": ("HIFU", "• ล้างหน้าให้สะอาด ไม่แต่งหน้ามา"),
    "iv drip": ("IV Drip", "• ทานอาหารและดื่มน้ำก่อนมาทำ"),
}

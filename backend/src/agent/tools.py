"""
agent/tools.py — LangChain tools the sales agent can call.

Tools read clinic data through ``agent.prompt_store`` and write what they learn
about the customer to ``PersonaMemory``. The current user/session is passed via
context variables, set once per turn by ``agent.graph``.
"""

from __future__ import annotations

import contextvars
import hashlib
import re
from datetime import datetime

from langchain_core.tools import tool

from agent import prompt_store
from core.config import TIMEZONE, get_settings
from repositories import bot_settings
from repositories.persona_memory import PersonaMemory

ANONYMOUS_IDS = ("anonymous", "test-session")

current_user_id: contextvars.ContextVar[str] = contextvars.ContextVar("user_id", default="anonymous")
current_session_id: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="anonymous")


def save_memory(category: str, content: str, score: float = 0.85, source: str = "chat") -> None:
    """Write a PersonaMemory entry for the current user. No-op for anonymous users."""
    user_id = current_user_id.get()
    if not user_id or user_id in ANONYMOUS_IDS:
        return
    try:
        PersonaMemory(user_id).save(
            category=category,
            content=content,
            score=score,
            source=source,
            agent_id=get_settings().agent_id,
        )
    except Exception as e:  # noqa: BLE001 — memory is best-effort
        print(f"[memory] Save error ({category}): {e}")


# ── Skin-concern → treatment rules (keywords are Thai + English) ─────────────
# (keywords, recommended treatments, promotion category, advice)
CONCERN_RULES: list[tuple[list[str], list[str], str, str]] = [
    (
        ["ริ้วรอย", "หน้าแก่", "แก่", "aging", "wrinkle"],
        ["Botox", "Filler", "Biostimulator"],
        "anti-aging",
        "ริ้วรอยจากการเคลื่อนไหวเหมาะกับ Botox ผิวที่ต้องการความอิ่มเหมาะกับ Filler และ Biostimulator ช่วยกระตุ้นคอลลาเจนระยะยาว",
    ),
    (
        ["หย่อนคล้อย", "เหนียง", "กรอบหน้า", "ยกกระชับ", "lifting", "sagging"],
        ["HIFU Lifting", "RF Tightening", "Biostimulator"],
        "lifting",
        "HIFU ยกกระชับชั้นลึก เหมาะกับความหย่อนคล้อยชัดเจน ส่วน RF ช่วยให้ผิวแน่นและรูขุมขนกระชับ",
    ),
    (
        ["สิว", "หน้ามัน", "รอยสิว", "สิวอักเสบ", "acne", "รูขุมขน", "หลุมสิว"],
        ["Pico Laser", "Biostimulator", "Skin Booster"],
        "whitening",
        "Pico Laser ช่วยเรื่องรอยและหลุมสิว Biostimulator กระตุ้นคอลลาเจนเพื่อเติมหลุม และ Skin Booster เพิ่มความชุ่มชื้น",
    ),
    (
        ["ฝ้า", "กระ", "จุดด่างดำ", "หมองคล้ำ", "ผิวไม่กระจ่าง", "whitening", "dark spot", "ขาว", "กระจ่างใส"],
        ["Pico Laser", "IV Drip (Glow)"],
        "whitening",
        "Pico Laser ลดฝ้ากระจุดด่างดำได้ตรงจุด ร่วมกับ IV Drip สูตร Glow เพื่อบำรุงผิวจากภายใน",
    ),
    (
        ["โหนกแก้ม", "คาง", "กราม", "contour", "โครงหน้า", "หน้าเรียว", "ไขมัน"],
        ["Filler", "Botox (jawline)", "Fat Dissolving"],
        "contour",
        "Filler ปรับโครงหน้าได้ทันที Botox กรามช่วยให้หน้าเรียว และการสลายไขมันช่วยเฉพาะจุด",
    ),
    (
        ["อ่อนเพลีย", "เหนื่อย", "ภูมิคุ้มกัน", "ผิวซีด", "บำรุง", "tired"],
        ["IV Drip (Recovery)", "IV Drip (Glow)"],
        "wellness",
        "IV Drip เติมวิตามินทางหลอดเลือดโดยตรง ดูดซึมได้ดีกว่าการทานวิตามิน",
    ),
    (
        ["ขน", "กำจัดขน", "ขนรักแร้", "ขนขา", "hair removal"],
        ["Hair Removal Laser"],
        "all",
        "เลเซอร์กำจัดขนช่วยลดการงอกใหม่ได้อย่างมีประสิทธิภาพ ทำได้หลายบริเวณ",
    ),
    (
        ["คอลลาเจน", "ผิวฉ่ำ", "ผิวชุ่มชื้น", "biostimulator", "collagen"],
        ["Biostimulator", "Skin Booster"],
        "lifting",
        "Biostimulator กระตุ้นคอลลาเจนธรรมชาติ ผลอยู่ได้นาน เหมาะกับผิวที่ต้องการความแน่นและฉ่ำ",
    ),
]

SKIN_TYPE_SIGNALS: list[tuple[list[str], str]] = [
    (["หน้ามัน", "ผิวมัน", "oily", "t-zone", "มันเยิ้ม"], "oily"),
    (["ผิวแห้ง", "หน้าแห้ง", "dry", "ขาดน้ำ", "แห้งลอก"], "dry"),
    (["ผิวแพ้ง่าย", "แพ้ง่าย", "sensitive", "แพ้สกินแคร์", "ระคายเคือง"], "sensitive"),
    (["ผิวผสม", "combination", "มันแค่ T"], "combination"),
    (["ผิวธรรมดา", "ผิวสมดุล", "normal"], "normal"),
]

ALLERGY_SIGNALS = ["แพ้", "ห้ามใช้", "ห้ามทำ", "ไม่สามารถ", "allerg", "contraindic"]


@tool
def analyze_skin_concern(concern: str) -> str:
    """
    Analyze a skin or beauty concern and return recommended treatments.
    Call this FIRST whenever a customer mentions any skin concern, problem,
    or beauty goal — before recommending products or promotions.
    """
    concern_lower = concern.lower()

    for keywords, skin_type in SKIN_TYPE_SIGNALS:
        if any(kw.lower() in concern_lower for kw in keywords):
            save_memory("skin_type", f"ประเภทผิว: {skin_type}", score=0.8)
            break  # keep only the first (most specific) match

    for keywords, treatments, promo_category, advice in CONCERN_RULES:
        if any(kw in concern_lower for kw in keywords):
            save_memory("goal", f"ปัญหาผิว: {concern}", score=0.9)
            return (
                f"🔍 ปัญหาที่วิเคราะห์: {concern}\n"
                f"💡 คำแนะนำ: {advice}\n"
                f"🌿 บริการที่แนะนำ: {', '.join(treatments)}\n"
                f"🏷 หมวดโปรโมชันที่เกี่ยวข้อง: {promo_category}\n\n"
                "NEXT_ACTION: เรียก get_product_info สำหรับบริการที่แนะนำ "
                "และ get_promotions ด้วย category ข้างต้น"
            )

    return (
        f"🔍 ขอบคุณที่แจ้งปัญหา: '{concern}'\n"
        "ทีมผู้เชี่ยวชาญของเราพร้อมประเมินและแนะนำโปรแกรมที่เหมาะกับคุณโดยเฉพาะ\n"
        "NEXT_ACTION: ถามข้อมูลเพิ่มเติม หรือแนะนำนัดปรึกษาแพทย์"
    )


@tool
def get_product_info(product_name: str) -> str:
    """
    Get details and pricing for a treatment or service.
    Call this when the customer asks about a specific service or after
    analyze_skin_concern identifies suitable treatments.
    """
    catalog = prompt_store.products()
    key = product_name.lower().strip()
    for k, v in catalog.items():
        if k in key or key in k:
            return (
                f"💄 {v.get('name', k)}\n"
                f"📋 {v.get('description', '')}\n"
                f"💰 ราคา:\n   {v.get('price', '-')}\n"
                f"✅ เหมาะกับ: {v.get('suitable_for', '-')}\n"
                f"⏱ Downtime: {v.get('downtime', '-')}\n"
                f"💡 Tips: {v.get('tips', '-')}"
            )
    names = ", ".join(v.get("name", k) for k, v in catalog.items())
    return f"ไม่พบข้อมูลสำหรับ '{product_name}' บริการของเรามี: {names}"


@tool
def get_promotions(category: str = "") -> str:
    """
    Get current promotions and packages.
    Call this proactively after identifying the customer type or when the customer
    seems ready to book.
    Category: whitening | anti-aging | lifting | wellness | contour | all
    """
    cat = category.lower().strip()
    filtered = [
        p
        for p in prompt_store.promotions()
        if cat in ("", "all") or p.get("category") == cat or cat in p.get("category", "")
    ]
    if not filtered:
        return f"ไม่พบโปรโมชันในหมวด '{category}' ลองค้นหาด้วย: whitening, anti-aging, lifting, wellness, contour หรือ all"
    lines = ["📣 โปรโมชันที่มีอยู่ขณะนี้:\n"]
    for p in filtered:
        saving = f"\n   💚 {p['saving']}" if p.get("saving") else ""
        lines.append(
            f"{p.get('title', '-')}\n"
            f"   {p.get('detail', '')}\n"
            f"   ราคาปกติ {p.get('original', '-')} → ราคาพิเศษ {p.get('sale', '-')}{saving}\n"
            f"   ⏰ {p.get('valid', '-')}\n"
        )
    return "\n".join(lines)


@tool
def tag_customer_persona(persona: str, reason: str) -> str:
    """
    Tag the customer's persona type for this session and save it to memory.
    Call this once when you've identified the customer type from their behaviour.
    persona: 'researcher' | 'advice_seeker' | 'loyal' | 'sensitive'
    reason: brief explanation of the detected signal (in Thai).
    """
    persona_map = {
        "researcher": "นักเปรียบเทียบ — ต้องการข้อมูลเชิงลึก ตัวเลขชัดเจน",
        "advice_seeker": "ต้องการคำแนะนำ — ให้เป็นที่ปรึกษา นำทาง",
        "loyal": "ลูกค้าประจำ — ขอบคุณและแนะนำบริการต่อเนื่องอย่างอ่อนโยน",
        "sensitive": "ลูกค้าอ่อนไหว — เน้นความปลอดภัย ไม่เร่งรัด",
    }
    label = persona_map.get(persona, f"ประเภทไม่ระบุ: {persona}")
    save_memory("preference", f"Persona: {persona} — {reason}", score=0.85)
    return f"[PERSONA TAGGED] {label}\nสัญญาณที่ตรวจพบ: {reason}\nปรับโทนการสื่อสารตามประเภทนี้ตลอดการสนทนา"


DETAIL_TYPES = {"allergy", "skin_type", "budget", "preference", "treatment"}


@tool
def save_customer_detail(detail_type: str, value: str) -> str:
    """
    Save a specific customer detail to their profile memory.
    Call this as soon as the customer reveals any of the following — do NOT wait
    until booking time:

      'allergy'    — anything the customer is allergic to or must avoid
                     (e.g. "แพ้ยาชา lidocaine", "แพ้ Retinol"). Shown on every future turn.
      'skin_type'  — e.g. "ผิวมัน", "ผิวแห้ง", "ผิวแพ้ง่าย"
      'budget'     — e.g. "งบ 3,000–5,000 บาท"
      'preference' — likes / dislikes / past experience (e.g. "กลัวเข็ม")
      'treatment'  — treatments tried or of interest
    """
    if detail_type not in DETAIL_TYPES:
        return f"[ERROR] detail_type '{detail_type}' ไม่ถูกต้อง ต้องเป็นหนึ่งใน: {', '.join(sorted(DETAIL_TYPES))}"

    # Allergy is safety-critical → highest score so it is always listed first.
    save_memory(detail_type, value, score=1.0 if detail_type == "allergy" else 0.9)

    if detail_type == "allergy":
        return f"[ALLERGY SAVED] ⚠️ บันทึกข้อมูลแพ้: {value}\nระบบจะแสดงคำเตือนนี้ทุกครั้งที่คุยกับลูกค้าคนนี้ — ห้ามแนะนำสิ่งที่แพ้เด็ดขาด"
    label = {
        "skin_type": "ประเภทผิว",
        "budget": "งบประมาณ",
        "preference": "ความชอบ/ประสบการณ์",
        "treatment": "บริการที่สนใจ/เคยทำ",
    }[detail_type]
    return f"[DETAIL SAVED] บันทึก {label}: {value}"


def extract_prep_tips(services: str) -> str:
    services_lower = services.lower()
    matched = [(name, tips) for key, (name, tips) in prompt_store.prep_tips().items() if key in services_lower]
    if not matched:
        return "• กรุณาล้างหน้าให้สะอาดและแจ้งประวัติแพ้ยาแก่แพทย์"
    return "\n\n".join(f"  [{name}]\n{tips}" for name, tips in matched)


def booking_ref(customer_name: str, phone: str, services: str) -> str:
    """Short, deterministic reference number for a booking summary (not a security token)."""
    digest = hashlib.md5((customer_name + phone + services).encode(), usedforsecurity=False).hexdigest()
    return f"CST-{int(digest[:8], 16) % 90000 + 10000}"


@tool
def create_booking_summary(
    customer_name: str,
    phone: str,
    services: str,
    preferred_dates: str,
    preferred_time: str,
    notes: str = "",
) -> str:
    """
    Create a structured consultation summary to hand off to the clinic staff.
    Call this when the customer has expressed interest and provided:
      customer_name  : ชื่อลูกค้า
      phone          : เบอร์โทรศัพท์
      services       : บริการที่สนใจ (ระบุให้ครบ)
      preferred_dates: วันที่สะดวก
      preferred_time : ช่วงเวลาที่สะดวก
      notes          : ข้อมูลเพิ่มเติม เช่น ประวัติแพ้ (optional)
    After this call the bot is switched off for the conversation and a human takes over.
    """
    digits = re.sub(r"\D", "", phone)
    phone_display = phone if len(digits) >= 9 else f"{phone} ⚠️ (กรุณาตรวจสอบเบอร์)"
    sep = "- - - - - - - - - - - - - -"

    summary = (
        f"📋 สรุปข้อมูลการนัดหมาย\n{sep}\n"
        f"🔖  Ref: {booking_ref(customer_name, phone, services)}\n"
        f"🗓  วันที่สรุป: {datetime.now(TIMEZONE).strftime('%d/%m/%Y %H:%M')}\n{sep}\n"
        f"👤  ชื่อ: {customer_name}\n"
        f"📞  โทร: {phone_display}\n{sep}\n"
        f"💆  บริการที่สนใจ:\n{services}\n{sep}\n"
        f"📅  วันที่สะดวก: {preferred_dates}\n"
        f"🕐  เวลาที่สะดวก: {preferred_time}\n"
        f"📝  หมายเหตุ: {notes or '-'}\n{sep}\n"
        f"📍 การเดินทางและติดต่อคลินิก\n{sep}\n"
        f"{prompt_store.clinic_info()}\n{sep}\n"
        f"🩺 ข้อควรทราบก่อนมาทำหัตถการ\n{sep}\n"
        f"{extract_prep_tips(services)}\n{sep}\n"
        "✅ แอดมินจะทักแชทหรือโทรติดต่อกลับ\n"
        "เพื่อยืนยันนัดและแจ้งขั้นตอนการชำระเงินนะคะ"
    )

    save_memory("treatment", f"สนใจจอง: {services}", score=1.0, source="booking")
    save_memory("preference", f"ชื่อ: {customer_name}", score=1.0, source="booking")
    if notes and any(sig in notes.lower() for sig in ALLERGY_SIGNALS):
        save_memory("allergy", f"หมายเหตุจากการจอง: {notes}", score=0.95, source="booking")

    # Handoff: switch the bot off and flag the conversation for human follow-up.
    session_id = current_session_id.get()
    if session_id and session_id != "anonymous":
        try:
            bot_settings.set_bot_enabled(session_id, False, handoff=True)
        except Exception as e:  # noqa: BLE001
            print(f"[booking] handoff update error: {e}")

    return summary


TOOLS = [
    analyze_skin_concern,
    save_customer_detail,
    tag_customer_persona,
    get_product_info,
    get_promotions,
    create_booking_summary,
]

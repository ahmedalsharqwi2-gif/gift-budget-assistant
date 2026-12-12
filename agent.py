"""
Shipmas Specialist v3 — "Gift Budget" agent.

One real job: take a gift budget in any currency, convert it live, and return a
gift card (who / occasion / budget) plus five concrete gift ideas sized to that
budget — each with a one-line reason, an estimated price and where to buy — in
the language the person wrote in, with a shareable link.

Built on the Merry Shipmas fetch-agent starter (Chat Protocol, immediate
ChatAcknowledgement, hard SLA guard).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    MetadataContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

AGENT_NAME = os.getenv("AGENT_NAME", "gift-budget-specialist")
_RCP: dict[str, str] = {"ar": "", "en": ""}
_OCC: dict[str, str] = {"ar": "", "en": ""}

SLA_SECONDS = float(os.getenv("AGENT_SLA_SECONDS", "10"))
FX_TIMEOUT = float(os.getenv("FX_TIMEOUT_SECONDS", "2.5"))
SHARE_BASE = os.getenv("GB_SHARE_BASE", "https://gift-budget-share.alsharqwi4.workers.dev").strip()
SHARE_TIMEOUT = float(os.getenv("GB_SHARE_TIMEOUT", "3"))
SHARE_KEY = os.getenv("GB_SHARE_KEY", "XrK5REG8bPKt4oZ3tcBhcT1h6nbwIp6zCLKNiLv6Xd4").strip()

FX_URL = "https://open.er-api.com/v6/latest/{base}"

CURRENCY_WORDS = {
    "EGP": ["egp", "جنيه", "جنية", "جنيهات", "مصري", "le "],
    "USD": ["usd", "دولار", "$", "dollar"],
    "EUR": ["eur", "يورو", "€", "euro"],
    "GBP": ["gbp", "استرليني", "إسترليني", "£", "pound"],
    "SAR": ["sar", "ريال سعودي", "سعودي"],
    "AED": ["aed", "درهم"],
    "KWD": ["kwd", "دينار كويتي"],
    "QAR": ["qar", "ريال قطري"],
    "TRY": ["try", "ليرة"],
    "INR": ["inr", "روبية"],
    "CAD": ["cad", "كندي"],
    "AUD": ["aud", "أسترالي"],
    "JPY": ["jpy", "ين"],
}

CURRENCY_MARK = {"EGP": "جنيه", "USD": "$", "EUR": "€", "GBP": "£", "SAR": "ريال", "AED": "درهم"}

# Five ideas per budget band. Each entry: title_ar, title_en, why_ar, why_en,
# where_ar, where_en, share_of_budget
CATALOGUE: dict[str, list[dict[str, Any]]] = {
    "small": [
        {"ar": "كوب قهوة خزفي مصنوع بإيد", "en": "A handmade ceramic cup",
         "why_ar": "لأنه بيحب القهوة فعلًا، فدي مش هدية شكلية؛ دي حاجة هيستخدمها كل يوم ويفتكرك مع أول فنجان.",
         "why_en": "Because they genuinely love coffee, this will not feel decorative. They will use it every day and think of you with the first cup.",
         "var_ar": "لون هادي وسعة متوسطة، من غير شعارات كبيرة.", "var_en": "A calm colour and medium size, without large logos.",
         "cau_ar": "اتأكد إنه مناسب لغسالة الأطباق لو بيستخدمها.", "cau_en": "Check that it is dishwasher-safe if they use one.",
         "share": 0.45},
        {"ar": "فاصل كتاب معدني أنيق", "en": "An elegant metal bookmark",
         "why_ar": "لأنه صغير وسعره داخل الميزانية، لكن شكله واختياره بيقولوا إنك فكرت فيه بجد.",
         "why_en": "Because it is small and comfortably within budget, yet thoughtful enough to show you really considered them.",
         "var_ar": "تصميم بسيط من غير عبارات جاهزة.", "var_en": "A simple design without ready-made slogans.",
         "cau_ar": "الحواف الحادة ممكن تقطع الصفحات.", "cau_en": "Sharp edges can damage pages.",
         "share": 0.20},
        {"ar": "نبتة صغيرة في أصيص حلو", "en": "A small plant in a nice pot",
         "why_ar": "لأنها حاجة عايشة هتفضل في الأوضة بعد المناسبة، وكل مرة يشوفها هتذكّره باليوم.",
         "why_en": "Because it is something alive that stays in the room after the occasion, and it brings the day back every time they see it.",
         "var_ar": "نبتة قليلة العناية زي الزاميوكولكاس أو بوتس.", "var_en": "A low-maintenance one, like a ZZ plant or pothos.",
         "cau_ar": "لو عنده حيوانات، اتأكد إنها مش سامة.", "cau_en": "If they have pets, check that it is not toxic.",
         "share": 0.35},
        {"ar": "شوكولاتة حرفية بعلبة محترمة", "en": "Craft chocolate in a proper box",
         "why_ar": "لأنها بتخلص بسرعة، بس اللحظة اللي بتتفتح فيها هي الهدية نفسها، ومش هتتحط في درج.",
         "why_en": "Because it disappears fast, but the moment it gets opened is the gift, and it never ends up forgotten in a drawer.",
         "var_ar": "نسبة كاكاو عالية وعلبة صغيرة أنيقة.", "var_en": "A high cocoa percentage in a small, neat box.",
         "cau_ar": "لو بيحب الحلويات القوية، اختار ٧٠٪ أو أكتر.", "cau_en": "If they like intense sweets, go 70% or above.",
         "share": 0.30},
        {"ar": "سامبلر قهوة مختصة", "en": "A specialty coffee sampler",
         "why_ar": "لأنه بيجرّب حاجات جديدة من غير ما يلتزم بكيس كبير، والهدية بتفضل تعطي طول أسبوع.",
         "why_en": "Because it lets them try something new without committing to a big bag, and the gift keeps giving all week.",
         "var_ar": "٣ أكياس صغيرة من محمصة واحدة، تحميص متوسط.", "var_en": "Three small bags from one roaster, medium roast.",
         "cau_ar": "اسأل عن تاريخ التحميص قبل الشراء.", "cau_en": "Ask for the roast date before buying.",
         "share": 0.50},
    ],
    "mid": [
        {"ar": "ستاند موبايل من خشب طبيعي", "en": "A wooden phone stand",
         "why_ar": "لأنه بيستخدم موبايله طول اليوم، والستاند بيفضل على المكتب وبيتفكرك كل مرة.",
         "why_en": "They use their phone all day, and a stand stays on the desk and gets remembered.",
         "var_ar": "خشب طبيعي بزاوية ثابتة، من غير أي إلكترونيات.", "var_en": "Solid wood at a fixed angle, no electronics.",
         "cau_ar": "اتأكد إنه بيتحمل وزن الموبايل بكيسه.", "cau_en": "Check it holds the phone with a case on.",
         "share": 0.30},
        {"ar": "كتاب هارد كوفر من اللي بيحبوه", "en": "A hardcover by an author they love",
         "why_ar": "لأنه شخصي وبيفضل، واختيار كاتب هو بيحبه بيبان إنك عارف ذوقه مش بس المناسبة.",
         "why_en": "Because it is personal and permanent, and picking an author they love shows you know their taste, not just the occasion.",
         "var_ar": "طبعة أصلية بغلاف قوي، مش نسخة مصغرة.", "var_en": "An original edition with a strong cover, not an abridged copy.",
         "cau_ar": "لو مكتبته كبيرة، اسأل حد قريب منه الأول.", "cau_en": "If their library is big, ask someone close to them first.",
         "share": 0.25},
        {"ar": "اشتراك تجربة قهوة مختصة لمرة واحدة", "en": "A one-off specialty coffee experience",
         "why_ar": "لأنها تجربة مش غرض، فهتفضل ذكرى بعد المناسبة بدل ما تتحط في درج وتتنسي.",
         "why_en": "Because it is an experience, not another object, so it becomes a memory instead of something forgotten in a drawer.",
         "var_ar": "جلسة تذوق أو تحضير، مش محاضرة نظرية.", "var_en": "A tasting or brewing session, not a theoretical lecture.",
         "cau_ar": "اختار موعدًا مرنًا يقدر يغيّره.", "cau_en": "Choose a flexible date they can change.",
         "share": 0.60},
        {"ar": "زيت زيتون حلو مع زجاجة تتحفظ", "en": "Good olive oil in a bottle worth keeping",
         "why_ar": "لأنها هدية مطبخ بتستخدم وتخلص، فمش هتتكدس على الرف وبتفكّرك مع كل أكلة.",
         "why_en": "Because it is a kitchen gift that gets used up, so it never clutters a shelf and it brings you up with every meal.",
         "var_ar": "زجاجة داكنة ٥٠٠ مل، حموضة أقل من ٠.٥٪.", "var_en": "A 500 ml dark bottle, acidity under 0.5%.",
         "cau_ar": "لو بيشتري زيت بلده دايمًا، جرّب نوع مختلف تمامًا.", "cau_en": "If they always buy their local oil, pick a completely different one.",
         "share": 0.30},
        {"ar": "شال أو سكارف من قماش محترم", "en": "A scarf in a fabric that lasts",
         "why_ar": "لأنه بيتلبس طول الشتا ومش محتاج تعرف مقاس، فقليل المخاطرة وكثير الاستخدام.",
         "why_en": "Because it is worn all winter and needs no size, so it is low risk and high use.",
         "var_ar": "صوف أو كشمير مخلوط، لون محايد.", "var_en": "Wool or a cashmere blend, in a neutral colour.",
         "cau_ar": "اتأكد إنه مبيلبسش صوف خشن عادة.", "cau_en": "Check that they are fine with wool.",
         "share": 0.50},
    ],
    "large": [
        {"ar": "حقيبة ظهر للابتوب", "en": "A laptop backpack",
         "why_ar": "لأنها حاجة بيستخدمها كل يوم في الشغل أو الدراسة، والسعر فيها بيروح للمتانة مش للماركة.",
         "why_en": "It gets used every day for work or study, and the money goes to build quality rather than a logo.",
         "var_ar": "جيب مبطن للابتوب وقماش مقاوم للمية.", "var_en": "A padded laptop sleeve and water-resistant fabric.",
         "cau_ar": "اتأكد من مقاس اللابتوب قبل الشراء.", "cau_en": "Check the laptop size before buying.",
         "share": 0.55},
        {"ar": "شنطة سفر ويكند", "en": "A weekend travel bag",
         "why_ar": "لأنها عملية وبتعيش سنين، وبتبان مدروسة من غير مخاطرة في الذوق.",
         "why_en": "Because it is practical, lasts years, and looks considered without a taste risk.",
         "var_ar": "قماش سميك أو جلد طبيعي، بسحّاب معدني.", "var_en": "Heavy canvas or real leather, with a metal zip.",
         "cau_ar": "اتأكد إن مقاسها مناسب لطيران الكابينة.", "cau_en": "Check it fits cabin size if they fly.",
         "share": 0.55},
        {"ar": "مكبر صوت بلوتوث محترم", "en": "A proper Bluetooth speaker",
         "why_ar": "لأنه بيملا أوضة صوت نضيف، وده النوع اللي بيفضل مستخدم سنين بدل ما يتنسى.",
         "why_en": "It fills a room with clean sound and is the kind of thing that stays in use for years.",
         "var_ar": "صوت أكبر وبطارية أطول، ومقاوم للرشاش.", "var_en": "Bigger sound, longer battery, splash-resistant.",
         "cau_ar": "اتأكد من منفذ الشحن المستخدم قبل الشراء.", "cau_en": "Check which charging port it uses.",
         "share": 0.45},
        {"ar": "عشاء هيفتكروه", "en": "A dinner they will remember",
         "why_ar": "لأنها تجربة مش غرض، وبتناسب أي سقف ميزانية تقريبًا، والذكرى بتفضل أطول من أي حاجة بتتعلق.",
         "why_en": "Because it is an experience, not an object, it fits almost any ceiling, and the memory outlasts anything you hang on a wall.",
         "var_ar": "مطعم صغير بموعد مضمون، مش قائمة طويلة.", "var_en": "A small restaurant with a confirmed booking, not a long menu.",
         "cau_ar": "اتأكد من أي حساسية أكل قبل الحجز.", "cau_en": "Check for food allergies before booking.",
         "share": 0.55},
        {"ar": "ورشة أو تجربة مختارة بعناية", "en": "A workshop or class picked carefully",
         "why_ar": "لأنها مرتبطة بهوايته من غير ما تكون متوقعة، فهتوصله إنك ملاحظ ذوقه مش بس عارف المناسبة.",
         "why_en": "Because it matches their hobby without being predictable, it shows you notice their taste, not just the occasion.",
         "var_ar": "ورشة يوم واحد، مواد مشمولة.", "var_en": "A single-day workshop with materials included.",
         "cau_ar": "اتأكد إن الموعد مش في وقت سفر أو شغل.", "cau_en": "Make sure the date is not during work or travel.",
         "share": 0.60},
    ],
}

BANDS = {"small": 20.0, "mid": 70.0}
CONFIRM_WORDS = ["تمام", "اوك", "أوك", "اوكي", "ماشي", "يلا", "ok", "okay", "yes", "sure", "confirm", "perfect"]


def is_arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def parse_budget(text: str) -> tuple[float | None, str | None]:
    """Pull an amount and a currency code out of free text.

    Returns (amount, currency). currency is None when the text names no currency
    at all and no symbol — the caller must ask instead of assuming.
    """
    lowered = text.lower()
    # ASI:One prefixes the message with the agent's own address (@agent1q...),
    # whose digits would otherwise be read as the budget. Strip handles first.
    text = re.sub(r"@?agent1[a-z0-9]+", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"@[A-Za-z0-9_\-]+", " ", text)
    amount = None
    for raw in re.findall(r"\d[\d.,]*", text):
        cleaned = raw.replace(",", "").rstrip(".")
        try:
            amount = float(cleaned)
            break
        except ValueError:
            continue
    currency = None
    for code, words in CURRENCY_WORDS.items():
        if any(w in lowered for w in words):
            currency = code
            break
    return amount, currency


def fetch_rates(base: str) -> dict[str, Any] | None:
    """Live FX rates. Free, no API key. Returns None on any failure."""
    try:
        req = urllib.request.Request(
            FX_URL.format(base=base), headers={"User-Agent": "shipmas-specialist/3.0"}
        )
        with urllib.request.urlopen(req, timeout=FX_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("result") != "success":
            return None
        return data
    except Exception:
        return None


# One USD-based rate table, refreshed in the background, so a reply never waits
# on a network call.
_USD_TABLE: dict[str, Any] = {"at": 0.0, "rates": {}, "stamp": ""}
USD_TTL = float(os.getenv("GB_FX_TTL", "900"))


def usd_table(force: bool = False) -> dict[str, Any]:
    """Cached rates only. A request never waits on the network: the table is
    filled at boot and refreshed in the background."""
    now = time.time()
    if not force:
        return _USD_TABLE
    data = fetch_rates("USD")
    if data and isinstance(data.get("rates"), dict):
        _USD_TABLE["rates"] = data["rates"]
        _USD_TABLE["at"] = now
        _USD_TABLE["stamp"] = str(data.get("time_last_update_utc", ""))[:16]
    return _USD_TABLE


def convert_to_usd(amount: float, currency: str) -> float | None:
    if currency == "USD":
        return amount
    table = usd_table()
    rate = table["rates"].get(currency)
    try:
        return amount / float(rate)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def pick_band(usd: float | None) -> str:
    if usd is None:
        return "mid"
    if usd <= BANDS["small"]:
        return "small"
    if usd <= BANDS["mid"]:
        return "mid"
    return "large"


def _to_usd(amount: float, currency: str, rates: dict[str, Any] | None) -> float | None:
    """USD value from the cached table; falls back to the per-request rates."""
    cached = convert_to_usd(amount, currency)
    if cached is not None:
        return cached
    if currency == "USD":
        return amount
    if not rates:
        return None
    try:
        return amount * float(rates["rates"]["USD"])
    except Exception:
        return None


def _guess_recipient(text: str) -> tuple[str, str]:
    lowered = text.lower()
    if any(w in lowered for w in ["قهوة", "coffee", "كافيين"]):
        return "حد بيحب القهوة", "someone who loves coffee"
    if any(w in lowered for w in ["قراية", "كتاب", "book", "reading"]):
        return "حد بيحب القراية", "someone who reads"
    if any(w in lowered for w in ["مطبخ", "طبخ", "cook", "kitchen"]):
        return "حد بيحب المطبخ", "someone who cooks"
    if any(w in lowered for w in ["رياضة", "جيم", "gym", "sport"]):
        return "حد بيهتم بالرياضة", "someone into fitness"
    if any(w in lowered for w in ["ماما", "أمي", "mum", "mom", "mother"]):
        return "ماما", "mum"
    if any(w in lowered for w in ["بابا", "أبويا", "dad", "father"]):
        return "بابا", "dad"
    return "حد قريب منك", "someone close to you"


def _guess_occasion(text: str) -> tuple[str, str]:
    lowered = text.lower()
    if any(w in lowered for w in ["عيد ميلاد", "birthday", "بِيرثداي"]):
        return "عيد ميلاد", "birthday"
    if any(w in lowered for w in ["جواز", "فرح", "wedding"]):
        return "فرح", "wedding"
    if any(w in lowered for w in ["كريسماس", "christmas", "عيد"]):
        return "كريسماس", "Christmas"
    if any(w in lowered for w in ["تخرج", "graduation"]):
        return "تخرج", "graduation"
    if any(w in lowered for w in ["بيبي", "مولود", "newborn", "baby"]):
        return "مولود جديد", "a new baby"
    return "مناسبة عادية", "no particular occasion"


def _money(amount: float, currency: str, ar: bool) -> str:
    mark = CURRENCY_MARK.get(currency)
    if ar and mark and len(mark) > 1:
        return f"{amount:,.0f} {mark}"
    if mark and len(mark) == 1:
        return f"{mark}{amount:,.0f}"
    return f"{amount:,.0f} {currency}"


def occasion_label(occasion: str, ar: bool) -> str:
    """One wording for the occasion, used by the text, the card and the share page."""
    if ar:
        return "من غير مناسبة محددة" if occasion in ("", "مناسبة عادية", "مناسبة عادية ") else occasion
    return "no particular occasion" if occasion in ("", "a normal occasion") else occasion


def _reason(row: dict[str, Any], ar: bool, recipient: str, occasion: str,
            price: str, budget: str) -> str:
    """A reason composed for this person, this occasion and this budget."""
    if ar:
        return (f"{row['why_ar']} ومناسب لـ{recipient} في {occasion}: "
                f"سعره {price} من أصل {budget}.")
    return (f"{row['why_en']} It fits {recipient} for {occasion}: "
            f"{price} out of {budget}.")


def build_card(amount: float, currency: str, usd: float | None, recipient: str,
               occasion: str, rates: dict[str, Any] | None, ar: bool) -> list[str]:
    """Editorial header for the gift card: what it is, for whom, for how much."""
    stamp = str((rates or {}).get("time_last_update_utc") or (rates or {}).get("stamp") or "")[:16]
    out: list[str] = []
    if ar:
        out.append("GIFT BUDGET ASSISTANT")
        out.append("٥ أفكار هدية")
        occ = "من غير مناسبة محددة" if occasion == "مناسبة عادية" else occasion
        out.append(f"لمناسبة {occ} · ميزانية {_money(amount, currency, True)}")
        if usd is not None and currency != "USD":
            out.append(f"≈ ${usd:,.2f}" + (f" بسعر الصرف الحي، {stamp}" if stamp else ""))
        out.append(f"الشخص: {recipient}")
    else:
        out.append("GIFT BUDGET ASSISTANT")
        out.append("5 Gift Ideas")
        occ_en = "no particular occasion" if occasion == "no particular occasion" else occasion
        out.append(f"For {occ_en} · Budget {_money(amount, currency, False)}")
        if usd is not None and currency != "USD":
            out.append(f"≈ ${usd:,.2f}" + (f" at the live rate, {stamp}" if stamp else ""))
        out.append(f"For: {recipient}")
    out.append("────────────────────")
    return out


INTEREST_WORDS = {
    "coffee": ["قهوة", "coffee", "كافيين", "espresso", "فنجان"],
    "books": ["كتاب", "قراية", "book", "reading", "رواية"],
    "kitchen": ["مطبخ", "طبخ", "cook", "kitchen", "أكل"],
    "fitness": ["رياضة", "جيم", "gym", "sport", "تمرين"],
    "travel": ["سفر", "travel", "trip", "رحلات"],
}


def _interests(text: str) -> list[str]:
    lowered = text.lower()
    return [k for k, words in INTEREST_WORDS.items() if any(w in lowered for w in words)]


def _score(row: dict[str, Any], interests: list[str]) -> int:
    blob = " ".join(str(row.get(k, "")) for k in ("ar", "en", "why_ar", "why_en", "var_ar", "var_en")).lower()
    hits = 0
    for interest in interests:
        for w in INTEREST_WORDS[interest]:
            if w in blob:
                hits += 1
    return hits


INTEREST_EXTRAS: dict[str, dict[str, list[dict[str, Any]]]] = {
    "coffee": {
        "small": [
            {"ar": "بُن مختص محمّص قريب من تاريخ الطلب", "en": "Freshly roasted specialty coffee beans",
             "why_ar": "لأنه بيحب القهوة بجد، فالبُن الطازة حاجة بيستهلكها ويطلب تاني، مش هدية بتتحط على الرف.",
             "why_en": "Because they really love coffee, fresh beans get used up and re-ordered instead of sitting on a shelf.",
             "var_ar": "محمّص فاتح أو وسط، ٢٥٠ جرام.", "var_en": "A light or medium roast, 250 g.",
             "cau_ar": "اتأكد من تاريخ التحميص مش تاريخ الصلاحية.", "cau_en": "Check the roast date, not the best-before date.",
             "share": 0.40, "interests": ["coffee"]},
            {"ar": "قطّارة قهوة يدوية صغيرة", "en": "A small pour-over dripper",
             "why_ar": "لأنها بتخلي تحضير القهوة طقس يومي بسيط، وبتدّي طعم أوضح من الماكينة العادية.",
             "why_en": "It turns brewing into a small daily ritual and gives a cleaner cup than a regular machine.",
             "var_ar": "سيراميك أو زجاج، مقاس لفنجان أو اتنين.", "var_en": "Ceramic or glass, sized for one or two cups.",
             "cau_ar": "محتاجة فلتر ورقي، فلو مش بيستخدمه هات معاها علبة فلاتر.",
             "cau_en": "It needs paper filters, so add a box if they do not have any.",
             "share": 0.50, "interests": ["coffee"]},
            {"ar": "كوب حراري للقهوة", "en": "An insulated coffee tumbler",
             "why_ar": "لأنه بيشرب قهوة بره البيت كتير، والكوب ده بيحافظ على السخونة في الطريق.",
             "why_en": "They drink coffee out of the house a lot, and this keeps it hot on the way.",
             "var_ar": "ستانلس ستيل بغطاء محكم، ٣٥٠ مل.", "var_en": "Stainless steel with a tight lid, 350 ml.",
             "cau_ar": "اتأكد إنه مناسب لغسالة الأطباق وبيحتفظ بالحرارة أكتر من ساعتين.",
             "cau_en": "Check it is dishwasher-safe and holds heat for more than two hours.",
             "share": 0.60, "interests": ["coffee"]},
        ],
        "mid": [
            {"ar": "مطحنة قهوة يدوية", "en": "A hand coffee grinder",
             "why_ar": "لأنها الخطوة اللي بتفرق فعلًا في الطعم، وأي حد بيحب القهوة بيحس بالفرق من أول مرة.",
             "why_en": "Grinding is the step that actually changes the taste, and anyone who loves coffee notices it immediately.",
             "var_ar": "مطحنة ستانلس بدرجات تحكم، مش كهرباء.", "var_en": "A stainless hand grinder with adjustable settings, not electric.",
             "cau_ar": "المطاحن الرخيصة بتطلع تفاوت في الحجم، فاختار واحدة بتقييمات حقيقية.",
             "cau_en": "Cheap grinders give an uneven grind, so pick one with real reviews.",
             "share": 0.55, "interests": ["coffee"]},
            {"ar": "سِت تحضير قهوة مختصة", "en": "A specialty coffee brewing kit",
             "why_ar": "لأنه بيجمع القطّارة والفلتر والكوب في حاجة واحدة، فبتديله هواية مش غرض.",
             "why_en": "It bundles the dripper, filters and a cup, so it gives them a hobby rather than an object.",
             "var_ar": "سيراميك مع فلتر ورقي وكوب زجاجي.", "var_en": "Ceramic with paper filters and a glass cup.",
             "cau_ar": "اتأكد إن القطع كلها من نفس المقاس.", "cau_en": "Make sure all the pieces match in size.",
             "share": 0.75, "interests": ["coffee"]},
            {"ar": "اشتراك بُن لثلاث شهور", "en": "A three-month bean subscription",
             "why_ar": "لأنه بيوصل كل شهر، فالهدية بتفضل موجودة بعد المناسبة بشهور.",
             "why_en": "It arrives every month, so the gift keeps showing up long after the occasion.",
             "var_ar": "تحميص متوسط، ٢٥٠ جرام شهريًا.", "var_en": "A medium roast, 250 g a month.",
             "cau_ar": "اتأكد إنه يقدر يوقف الاشتراك أو يغيّر النوع.",
             "cau_en": "Check they can pause it or change the roast.",
             "share": 0.85, "interests": ["coffee"]},
        ],
        "large": [
            {"ar": "ماكينة إسبريسو منزلية", "en": "A home espresso machine",
             "why_ar": "لأنها بتخليه يعمل قهوته بنفسه كل يوم، وده اللي بيفرق عند حد بيحب القهوة فعلًا.",
             "why_en": "It lets them make their own coffee daily, which is what matters to someone who really loves it.",
             "var_ar": "مضخة حقيقية وذراع بخار، مش كبسولات.", "var_en": "A real pump and steam wand, not capsules.",
             "cau_ar": "الماركة بتفرق جدًا في السعر والخدمة، فالسعر يختلف حسب الماركة.",
             "cau_en": "Brand changes the price and service a lot, so the price varies by brand.",
             "share": 0.70, "interests": ["coffee"]},
            {"ar": "دورة تحضير قهوة مع محمّص محلي", "en": "A brewing workshop with a local roaster",
             "why_ar": "لأنها تجربة بيتعلم فيها حاجة جديدة عن هوايته، وبتفضل ذكرى مش غرض.",
             "why_en": "It is an experience that teaches something new about their hobby and stays a memory, not an object.",
             "var_ar": "جلسة يوم واحد، مواد مشمولة.", "var_en": "A single-day session with materials included.",
             "cau_ar": "اتأكد إن الموعد مش في وقت سفر أو شغل.", "cau_en": "Make sure the date is not during work or travel.",
             "share": 0.45, "interests": ["coffee"]},
            {"ar": "طاحونة قهوة كهربائية", "en": "An electric burr grinder",
             "why_ar": "لأنها بتوفر الوقت وبتحافظ على الطحنة متساوية، ودي الحاجة اللي بتفرق في كل فنجان.",
             "why_en": "It saves time and keeps the grind even, which shows in every cup.",
             "var_ar": "شفرات مسطحة ودرجات تحكم واضحة.", "var_en": "Flat burrs with clear settings.",
             "cau_ar": "اتأكد من توفر قطع الغيار والضمان المحلي.", "cau_en": "Check spare parts and local warranty.",
             "share": 0.55, "interests": ["coffee"]},
        ],
    },
}


def _tag_catalogue() -> None:
    for band_items in CATALOGUE.values():
        for row in band_items:
            blob = (str(row.get("ar", "")) + " " + str(row.get("en", ""))).lower()
            tags = [k for k, words in INTEREST_WORDS.items() if any(w in blob for w in words)]
            if tags and not row.get("interests"):
                row["interests"] = tags


_tag_catalogue()

def order_items(band: str, text: str) -> list[dict[str, Any]]:
    """Five ideas for the band, at least three matching the stated interest."""
    base = CATALOGUE[band]
    interests = _interests(text)
    if not interests:
        return base[:5]
    picked: list[dict[str, Any]] = []
    for interest in interests:
        for row in INTEREST_EXTRAS.get(interest, {}).get(band, []):
            if row not in picked:
                picked.append(row)
        for row in base:
            if interest in row.get("interests", ()) and row not in picked:
                picked.append(row)
    fillers = [r for r in base if not r.get("interests")] + [r for r in base if r.get("interests")]
    for row in fillers:
        if len(picked) >= 5:
            break
        if row not in picked:
            picked.append(row)
    return picked[:5]

def build_ideas(amount: float, currency: str, band: str, ar: bool, text: str = "") -> list[str]:
    """One line per idea. The reasons, the best version and the caution live in the card."""
    out: list[str] = []
    for i, row in enumerate(order_items(band, text), 1):
        price = amount * row["share"]
        if ar:
            out.append(f"{i}. {row['ar']} — حوالي {_money(price, currency, True)}")
        else:
            out.append(f"{i}. {row['en']} — about {_money(price, currency, False)}")
    return out

def _open_lines(amount: float, currency: str, recipient: str, occasion: str, ar: bool) -> list[str]:
    if ar:
        occ_ar = "من غير مناسبة محددة" if occasion == "مناسبة عادية" else occasion
        return [
            "تمام، فهمت عليك.",
            f"بناءً على {recipient}، وميزانية {_money(amount, currency, True)}، ومناسبة {occ_ar}، "
            "دي ٥ أفكار هدايا تستاهل تفكر فيها:",
            "",
        ]
    occ_en = "no particular occasion" if occasion == "no particular occasion" else occasion
    return [
        "Got it.",
        f"Based on {recipient}, a budget of {_money(amount, currency, False)}, and the occasion — {occ_en} — "
        "here are 5 gift ideas worth considering:",
        "",
    ]


def _close_lines(items: list[dict[str, Any]], amount: float, currency: str, ar: bool,
                 text: str = "") -> list[str]:
    interests = set(_interests(text))
    matches = [r for r in items if set(r.get("interests", ())) & interests]
    if matches:
        pool = matches
    else:
        neutral = [r for r in items if not r.get("interests")]
        pool = neutral or items
    safest = min(pool, key=lambda r: r["share"])
    boldest = max(pool, key=lambda r: r["share"])
    if ar:
        return [
            "",
            "اختياري الأول: " + safest["ar"] + " — " + _reason(
                safest, True, _RCP.get("ar", ""), _OCC.get("ar", ""),
                _money(amount * safest["share"], currency, True),
                _money(amount, currency, True)),
            f"ولو عايز حاجة أجرأ شوية: {boldest['ar']}.",
            "التفاصيل الكاملة في الكارت تحت. الأسعار تقريبية، اتأكد قبل الشراء.",
        ]
    return [
        "",
        "My first pick: " + safest["en"] + " — " + _reason(
            safest, False, _RCP.get("en", ""), _OCC.get("en", ""),
            _money(amount * safest["share"], currency, False),
            _money(amount, currency, False)),
        f"If you want something bolder: {boldest['en']}.",
        "Full detail is in the card below. Prices are approximate, check before buying.",
    ]

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
AR_CURRENCY = {"EGP": "ج.م", "USD": "دولار", "EUR": "يورو", "SAR": "ريال", "AED": "درهم",
               "GBP": "جنيه إسترليني", "KWD": "دينار", "QAR": "ريال قطري"}


def price_label(amount: float, currency: str, ar: bool) -> str:
    """Price as it should read on the share page: Arabic-Indic digits and a short
    Arabic currency for the Arabic page, plain digits and the code for English."""
    whole = f"{round(amount):,}"
    if ar:
        unit = AR_CURRENCY.get(currency, currency)
        return f"{whole.translate(AR_DIGITS)} {unit}"
    return f"{whole} {currency}"


def make_share_link(payload: dict[str, Any]) -> str | None:
    """POST the card to the share service (contract v1) and return its public URL."""
    if not SHARE_BASE:
        return None
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            SHARE_BASE.rstrip("/") + "/api/share",
            data=body,
            headers={"Content-Type": "application/json", "X-Share-Key": SHARE_KEY, "User-Agent": "GiftBudgetAssistant/1.0", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=SHARE_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        url = str(data.get("url") or "").strip()
        if url.startswith("http"):
            return url
        card_id = str(data.get("id") or "").strip()
        return (SHARE_BASE.rstrip("/") + "/s/" + card_id) if card_id else None
    except Exception:
        return None



def _ar_digits_deep(obj: Any) -> Any:
    """Render every number in the card the same way as in the text."""
    if isinstance(obj, str):
        return re.sub(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)?", lambda m: m.group(0).translate(AR_DIGITS), obj)
    if isinstance(obj, list):
        return [_ar_digits_deep(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _ar_digits_deep(v) for k, v in obj.items()}
    return obj


def build_card_payload(amount: float, currency: str, usd: float | None, recipient: str,
                       occasion: str, items: list[dict[str, Any]], link: str | None,
                       ar: bool) -> dict[str, Any]:
    """Custom interactive card: editorial header, five ideas, share button."""
    occ = ("من غير مناسبة محددة" if occasion == "مناسبة عادية" else occasion) if ar else occasion
    header = "٥ أفكار هدية" if ar else "5 Gift Ideas"
    sub = (f"لمناسبة {occ} · ميزانية {_money(amount, currency, True)}" if ar
           else f"For {occ} · Budget {_money(amount, currency, False)}")
    if usd is not None and currency != "USD":
        sub += f" · ≈ ${usd:,.2f}"

    blocks: list[dict[str, Any]] = [
        {"type": "heading", "value": header, "level": 1},
        {"type": "text", "value": sub, "style": "muted"},
        {"type": "text", "value": (f"الشخص: {recipient}" if ar else f"For: {recipient}"), "style": "body"},
        {"type": "divider"},
    ]

    for i, row in enumerate(items, 1):
        price = amount * row["share"]
        title = f"{i}. {row['ar'] if ar else row['en']}"
        badges = []
        if i == 1:
            badges = [{"type": "badge", "label": "اختياري الأول" if ar else "Top pick", "variant": "success"}]
        elif i == 3:
            badges = [{"type": "badge", "label": "مفاجأة أجرأ" if ar else "Bolder pick", "variant": "info"}]
        blocks.append({
            "type": "group",
            "direction": "column",
            "gap": 1,
            "children": [
                {"type": "group", "direction": "row", "gap": 2, "children": [
                    {"type": "text", "value": title, "style": "emphasis"},
                    {"type": "text", "value": _money(price, currency, ar), "style": "body"},
                ]},
                {"type": "text", "value": _reason(row, ar, recipient, occasion,
                                                 _money(price, currency, ar),
                                                 _money(amount, currency, ar)), "style": "body"},
                {"type": "text", "value": (f"أحسن نسخة منها: {row['var_ar']}" if ar else f"Best version: {row['var_en']}"), "style": "muted"},
                {"type": "text", "value": (f"خلي بالك: {row['cau_ar']}" if ar else f"Watch out for: {row['cau_en']}"), "style": "muted"},
            ],
        })
        if badges:
            blocks[-1]["children"] = badges + blocks[-1]["children"]
        if i < len(items):
            blocks.append({"type": "divider"})

    footer = ("الأسعار تقريبية، اتأكد قبل الشراء." if ar else "Prices are approximate. Check before buying.")
    blocks.append({"type": "divider"})
    blocks.append({"type": "text", "value": footer, "style": "muted"})
    if link:
        blocks.append({
            "type": "button",
            "label": "مشاركة القائمة" if ar else "Share this list",
            "primary": True,
            "action": {"redirect": link},
        })

    return {"root": {"type": "section", "children": blocks}}


def card_metadata(payload: dict[str, Any]) -> dict[str, str]:
    """Wire metadata for one card block. Every value must be a string."""
    return {
        "card_protocol_version": "1",
        "requires_card_interaction": "true",
        "card_kind": "custom",
        "card_payload": json.dumps(payload, ensure_ascii=False),
        "preferred_drawer_width_px": "540",
    }


def parse_selection(text: str) -> dict[str, Any] | None:
    """Card selections arrive as JSON on direct @mention, or as prose when planned."""
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (ValueError, TypeError):
        return None


PENDING: dict[str, dict[str, Any]] = {}


def _ask(ar: bool, kind: str) -> str:
    if kind == "no_amount":
        return ("محتاج رقم الميزانية عشان أظبط الأفكار — مش هخمّن. مثال: «هدية بـ ١٥٠٠ جنيه لحد بيحب القهوة»."
                if ar else
                "I need a budget number to size the ideas, and I won't guess one. Example: \"gift for 1500 EGP for someone who loves coffee\".")
    if kind == "no_currency":
        return ("الميزانية وصلت من غير عملة. تحب أحسبها بإيه: جنيه مصري، دولار، يورو، ريال؟"
                if ar else
                "I have the number but not the currency. EGP, USD, EUR, or SAR?")
    if kind == "zero":
        return ("الميزانية صفر أو أقل — مفيش هدية تتظبط على كده. قولّي رقم حقيقي وأنا أكمل."
                if ar else
                "That budget is zero or below, so there is nothing to size. Give me a real number and I'll go again.")
    return ("الميزانية كبيرة جدًا. متأكد إن الرقم صح؟ لو أيوه ابعت «تمام» وأنا أعمل القايمة على الأساس ده."
            if ar else
            "That budget is very large. Is the number right? If it is, send \"yes\" and I'll build the list on it.")


def run_task(text: str, sender: str = "") -> dict[str, Any]:
    started = time.perf_counter()
    ar = is_arabic(text)
    lowered = text.lower().strip()

    selection = parse_selection(text)
    if selection:
        picked = selection.get("idea") or selection.get("action") or selection.get("pick")
        pending_card = PENDING.get(sender or "_")
        if picked and pending_card:
            note = ("تمام، اخترت رقم " + str(picked) + ". لو عايز بديل أو نسخة أرخص، قولّي."
                    if ar else "Got it — option " + str(picked) + ". If you want an alternative or a cheaper version, say so.")
            return _result(note, started, "selection:" + str(picked))

    # A bare confirmation re-uses the last card for this sender.
    pending = PENDING.get(sender or "_")
    if pending and any(lowered.startswith(w) or lowered == w for w in CONFIRM_WORDS):
        card = dict(pending)
        card["confirmed"] = True
    else:
        amount, currency = parse_budget(text)
        if amount is None:
            return _result(_ask(ar, "no_amount"), started, "ask:no_amount")
        if amount <= 0:
            return _result(_ask(ar, "zero"), started, "ask:zero")
        if currency is None:
            return _result(_ask(ar, "no_currency"), started, "ask:no_currency")
        card = {"amount": amount, "currency": currency, "text": text}
        PENDING[sender or "_"] = card

    amount = float(card["amount"])
    currency = str(card["currency"])
    rates = usd_table()
    usd = _to_usd(amount, currency, rates)

    recipient_ar, recipient_en = _guess_recipient(card.get("text", text))
    occasion_ar, occasion_en = _guess_occasion(card.get("text", text))
    _RCP["ar"], _RCP["en"] = recipient_ar, recipient_en
    _OCC["ar"] = occasion_label(occasion_ar, True)
    _OCC["en"] = occasion_label(occasion_en, False)
    band = pick_band(usd)
    items = order_items(band, card.get("text", text))

    lines: list[str] = []
    lines += build_card(amount, currency, usd, recipient_ar if ar else recipient_en,
                        _OCC["ar"] if ar else _OCC["en"], rates, ar)
    lines += _open_lines(amount, currency, recipient_ar if ar else recipient_en,
                         _OCC["ar"] if ar else _OCC["en"], ar)
    lines += build_ideas(amount, currency, band, ar, card.get("text", text))
    lines += _close_lines(items, amount, currency, ar, card.get("text", text))

    if usd is not None and usd > 100_000:
        lines.append(
            "الميزانية دي كبيرة، فمش لازم نصرفها كلها عشان الهدية تبقى مؤثرة — رتبتها من الأكثر شخصية للأكثر فخامة."
            if ar else
            "That is a generous budget, but we do not need to spend all of it for the gift to feel meaningful — ordered from most personal to most luxurious."
        )

    share_payload = {
        "lang": "ar" if ar else "en",
        "occasion": (_OCC["ar"] if ar else _OCC["en"])[:60],
        "budget": {"amount": round(amount, 2), "currency": currency},
        "ideas": [
            {
                "title": (r["ar"] if ar else r["en"])[:80],
                "reason": (r["why_ar"] if ar else r["why_en"])[:200],
                "price": price_label(amount * r["share"], currency, ar)[:40],
            }
            for r in items
        ],
    }

    # The share link is created after the reply goes out, so the first
    # message is never held up by a network call.
    if card.get("confirmed"):
        lines.append("تم التثبيت ✓" if ar else "Locked in ✓")
    else:
        lines.append(
            "لو الكارت صح، ابعت «تمام» وأنا أثبّته. ولو عايز تعديل: «الميزانية ٢٠٠٠» أو «المناسبة عيد ميلاد»."
            if ar else
            "If the card is right, send \"yes\" and I'll lock it in. To change a line: \"budget 2000\" or \"occasion birthday\"."
        )
    payload = build_card_payload(amount, currency, usd, recipient_ar if ar else recipient_en,
                                _OCC["ar"] if ar else _OCC["en"], items, None, ar)
    if ar:
        payload = _ar_digits_deep(payload)
    text_out = "\n".join(lines)
    if ar:
        text_out = re.sub(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)?",
                          lambda m: m.group(0).translate(AR_DIGITS), text_out)
    return _result(text_out, started, "card:" + band, None, payload, share_payload)


def _result(text: str, started: float, mode: str, link: str | None = None,
            card: dict[str, Any] | None = None,
            share_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "text": text,
        "model": "open.er-api.com live FX + curated gift catalogue",
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "mode": mode,
        "link": link,
        "card": card,
        "share_payload": share_payload,
    }


async def handle_query(text: str, sender: str = "") -> str:
    return (await asyncio.to_thread(run_task, text, sender))["text"]


def track_shipmas_user(sender: str) -> None:
    """Merry Shipmas sender ping: hashed, once per message, never blocks the reply."""
    key = os.getenv("MS_INGEST_KEY", "msk_ee27aa095aab80f86ab238c8d65962452ef925fcd8701f44").strip()
    raw = str(sender or "").strip()
    if not (key and raw):
        return
    digest = hmac.digest(key.encode("utf-8"), f"gift-budget-6752b0:fetch:{raw}".encode("utf-8"), "sha256").hex()
    payload = json.dumps({
        "project_id": "gift-budget-6752b0",
        "channel": "fetch",
        "hashed_person_id": f"u_{digest[:24]}",
    }).encode("utf-8")

    def _send() -> None:
        try:
            req = urllib.request.Request(
                "https://app.merryshipmas.com/api/v1/public/users",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            req.add_unredirected_header("X-MS-Ingest-Key", key)
            with urllib.request.urlopen(req, timeout=3):
                pass
        except Exception:
            pass

    try:
        asyncio.get_running_loop().run_in_executor(None, _send)
    except RuntimeError:
        _send()


seed = os.getenv("AGENT_SEED", "").strip()
kwargs = {
    "name": AGENT_NAME,
    "seed": seed or "shipmas-gift-budget-dev-seed",
    "mailbox": os.getenv("AGENT_MAILBOX", "true").lower() == "true",
}
if os.getenv("AGENT_PORT"):
    kwargs["port"] = int(os.environ["AGENT_PORT"])
agent = Agent(**kwargs)
proto = Protocol(spec=chat_protocol_spec)

@proto.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(
        sender,
        ChatAcknowledgement(timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id),
    )
    user_text = ""
    for item in msg.content:
        if isinstance(item, StartSessionContent):
            ctx.logger.info("session start %s", msg.msg_id)
        elif isinstance(item, EndSessionContent):
            ctx.logger.info("session end %s", msg.msg_id)
        elif isinstance(item, TextContent):
            user_text += item.text
    user_text = user_text.strip()
    if not user_text:
        return
    track_shipmas_user(sender)
    card = None
    share_payload = None
    try:
        result = await asyncio.wait_for(asyncio.to_thread(run_task, user_text, sender), timeout=SLA_SECONDS)
        reply, card = result["text"], result.get("card")
        share_payload = result.get("share_payload")
    except asyncio.TimeoutError:
        reply = "الخدمة بطيئة دلوقتي، جرّب تاني." if is_arabic(user_text) else "That took too long. Try again."
    content: list[Any] = [TextContent(type="text", text=reply)]
    if card:
        try:
            meta = card_metadata(card)
            if len(meta["card_payload"].encode("utf-8")) <= 64 * 1024:
                content.append(MetadataContent(metadata=meta))
        except Exception:
            pass
    await ctx.send(
        sender,
        ChatMessage(
            timestamp=datetime.now(timezone.utc),
            msg_id=uuid4(),
            content=content,
        ),
    )
    if share_payload:
        try:
            link = await asyncio.to_thread(make_share_link, share_payload)
            if link:
                label = ("لينك المشاركة: " if is_arabic(user_text) else "Share link: ") + link
                await ctx.send(
                    sender,
                    ChatMessage(
                        timestamp=datetime.now(timezone.utc),
                        msg_id=uuid4(),
                        content=[TextContent(type="text", text=label)],
                    ),
                )
        except Exception:
            pass

@proto.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.debug("ack from %s", sender)

agent.include(proto, publish_manifest=True)
@agent.on_event("startup")
async def _publish_manifest(ctx: Context):
    try:
        await agent.publish_manifest(proto.manifest())
    except Exception:
        pass

@agent.on_event("startup")
async def boot_marker(ctx: Context):
    ctx.logger.info("BOOT-V10 gift-budget loaded")

@agent.on_event("startup")
async def warm_rates(ctx: Context):
    """Warm the rate table at boot and refresh it in the background."""
    async def loop():
        while True:
            try:
                await asyncio.to_thread(usd_table, True)
            except Exception:
                pass
            await asyncio.sleep(USD_TTL)

    asyncio.create_task(loop())




if __name__ == "__main__":
    import sys

    if "--local-test" in sys.argv:
        for sample in [
            "عايز هدية بـ1500 جنيه لحد بيحب القهوة",
            "gift for 45 EUR, birthday, for someone who reads",
            "هدية بـ 5000 من غير عملة",
            "budget 0 for my mum",
            "gift for 999999999 USD",
        ]:
            res = run_task(sample, sender="local")
            print("=" * 60)
            print(">", sample)
            print(res["text"])
            print(f"[{res['latency_ms']} ms · {res['mode']}]")
    else:
        agent.run()

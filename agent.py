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
import logging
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
_log = logging.getLogger("gift-budget")
_RCP: dict[str, str] = {"ar": "", "en": ""}
_OCC: dict[str, str] = {"ar": "", "en": ""}

SLA_SECONDS = float(os.getenv("AGENT_SLA_SECONDS", "10"))
FX_TIMEOUT = float(os.getenv("FX_TIMEOUT_SECONDS", "2.5"))
SHARE_BASE = os.getenv("GB_SHARE_BASE", "https://gift-budget-share.alsharqwi4.workers.dev").strip()
SHARE_TIMEOUT = float(os.getenv("GB_SHARE_TIMEOUT", "8"))
SHARE_KEY = os.getenv("GB_SHARE_KEY", "").strip()
MS_INGEST_KEY = os.getenv("MS_INGEST_KEY", "").strip()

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
        {"en": "A handmade ceramic cup", "ar": "كوب خزفي مصنوع بإيد", "why_en": "Handmade means one of a kind, and a cup gets used every morning so it keeps reminding them of you.", "why_ar": "المصنوع بإيد بيبقى واحد بس زي صاحبه، والكوب بيتستخدم كل صباح فبيفضل يفتكره بيك.", "share": 0.45, "interests": ["coffee", "home"]},
        {"en": "A bag of freshly roasted coffee", "ar": "كيس بُن محمّص قريب", "why_en": "Fresh beans get used up and re-ordered, so it is a gift that keeps happening instead of sitting on a shelf.", "why_ar": "البُن الطازة بيخلص ويتطلب تاني، فدي هدية بتتكرر مش حاجة بتتحط على الرف.", "share": 0.4, "interests": ["coffee"]},
        {"en": "A small pour-over dripper", "ar": "قطّارة قهوة يدوية صغيرة", "why_en": "It turns brewing into a five-minute ritual and makes a better cup than most machines.", "why_ar": "بتخلي تحضير القهوة طقس خمس دقايق، وبتطلع فنجان أحسن من أغلب الماكينات.", "share": 0.4, "interests": ["coffee"]},
        {"en": "A metal bookmark with their initial", "ar": "فاصل كتاب معدني بحرف اسمه", "why_en": "Tiny, cheap, and it says you noticed what they do with their evenings.", "why_ar": "صغير ورخيص، وبقول إنك خدت بالك بيعمل إيه في ليله.", "share": 0.2, "interests": ["books"]},
        {"en": "A paperback by an author they already love", "ar": "رواية ورقية لمؤلف هو بيحبه", "why_en": "Picking a writer they trust shows you know their taste, not just the occasion.", "why_ar": "لما تختار كاتب هو واثق فيه، بيبان إنك عارف ذوقه مش بس المناسبة.", "share": 0.55, "interests": ["books"]},
        {"en": "A reading light that clips to the book", "ar": "كشاف قراية بيتعلق على الكتاب", "why_en": "It fixes the exact problem a reader has every night without changing anything about how they read.", "why_ar": "بيحل المشكلة اللي القارئ بيقابلها كل ليلة من غير ما يغيّر حاجة في طريقة قرايته.", "share": 0.35, "interests": ["books"]},
        {"en": "A low-maintenance plant in a good pot", "ar": "نبتة قليلة العناية في أصيص حلو", "why_en": "Something alive stays in the room after the occasion, and they see it every day.", "why_ar": "حاجة عايشة بتفضل في الأوضة بعد المناسبة، وبيشوفها كل يوم.", "share": 0.5, "interests": ["plants", "home"]},
        {"en": "A pack of seeds for a herb window", "ar": "طقم بذور أعشاب للشباك", "why_en": "It gives a gardener something to do in the next weeks, not just a thing to keep.", "why_ar": "بتدي اللي بيحب الزرع شغل يعمله في الأسابيع الجاية، مش حاجة يخزنها بس.", "share": 0.3, "interests": ["plants", "kitchen"]},
        {"en": "A proper bar of craft chocolate", "ar": "بار شوكولاتة كرافت محترم", "why_en": "One good bar beats a big box of ordinary ones, and it is finished the same week.", "why_ar": "بار واحد كويس أحسن من علبة كبيرة عادية، وبيخلص في نفس الأسبوع.", "share": 0.35, "interests": ["chocolate"]},
        {"en": "A tin of loose-leaf tea from a single estate", "ar": "علبة شاي ورق من مزرعة واحدة", "why_en": "A tea drinker notices the difference on the first cup, and the tin stays on the counter.", "why_ar": "اللي بيشرب شاي بيفرق معاه من أول كوباية، والعلبة بتفضل على الرخامة.", "share": 0.35, "interests": ["tea"]},
        {"en": "A good olive oil in a dark bottle", "ar": "زيت زيتون حلو في زجاجة داكنة", "why_en": "It gets used in the kitchen and reminds them of you with every meal.", "why_ar": "بيتستخدم في المطبخ ويفكّرك مع كل أكلة.", "share": 0.45, "interests": ["kitchen"]},
        {"en": "A wooden spoon set", "ar": "طقم ملاعق خشب", "why_en": "Cheap, useful, and cooks keep them for years.", "why_ar": "رخيص ومفيد، واللي بيطبخ بيفضل يستخدمه سنين.", "share": 0.3, "interests": ["kitchen", "home"]},
        {"en": "A silicon spatula that does not scratch", "ar": "سكاتولا سيليكون مش بتجرح الحلة", "why_en": "A small upgrade they would never buy for themselves but use every day.", "why_ar": "تطوير صغير عمره ما هيشتريه لنفسه، بس بيستخدمه كل يوم.", "share": 0.25, "interests": ["kitchen"]},
        {"en": "A resistance band set", "ar": "طقم أستيك مطاطي للتمرين", "why_en": "It fits in a drawer and works for a home workout on a busy day.", "why_ar": "بيتشال في درج وبيشتغل لتمرين في البيت في يوم مزنوق.", "share": 0.4, "interests": ["fitness", "sports"]},
        {"en": "A massage ball for tight shoulders", "ar": "كورة مساج للكتف", "why_en": "Small, unglamorous, and the thing they reach for after a long day at a desk.", "why_ar": "صغيرة وغير فخمة، بس هي أول حاجة هيمد إيده عليها بعد يوم طويل على المكتب.", "share": 0.3, "interests": ["fitness", "wellness"]},
        {"en": "A printed photo in a plain frame", "ar": "صورة مطبوعة في برواز بسيط", "why_en": "A photo is the cheapest gift that people keep the longest.", "why_ar": "الصورة أرخص هدية وبتفضل أطول حاجة محفوظة.", "share": 0.35, "interests": ["photography", "home"]},
        {"en": "A phone lens clip", "ar": "عدسة موبايل تتعلق", "why_en": "For someone who photographs with their phone, it opens a shot they cannot take today.", "why_ar": "للي بيصور بموبايله، بتفتح له لقطة مش قادر ياخدها دلوقتي.", "share": 0.45, "interests": ["photography", "tech"]},
        {"en": "A cable organiser kit", "ar": "طقم تنظيم كابلات", "why_en": "Boring on purpose: the person with a messy desk notices it every single day.", "why_ar": "ممل عن قصد: اللي مكتبه مكركب بياخد باله منه كل يوم.", "share": 0.25, "interests": ["tech"]},
        {"en": "A book of Sudoku and crosswords", "ar": "كتاب سودوكو وكلمات متقاطعة", "why_en": "Something to do on a train that does not need a screen.", "why_ar": "حاجة تتعمل في القطر من غير شاشة.", "share": 0.2, "interests": ["books", "learning"]},
        {"en": "A set of fine-liner pens", "ar": "طقم أقلام فاين لاينر", "why_en": "Artists and note-takers both run out of these and both hate buying them.", "why_ar": "الرسّام واللي بياخد نوتس الاتنين بيخلصوا منها والاتنين بيكرهوا يشتروها.", "share": 0.3, "interests": ["art", "stationery", "writing"]},
        {"en": "A pocket notebook with a stiff cover", "ar": "نوتبوك جيب بغلاف صلب", "why_en": "It survives a bag, and it is the one thing writers always use up.", "why_ar": "بيستحمل الشنطة، وهو الحاجة الوحيدة اللي الكاتب بيخلصها دايمًا.", "share": 0.25, "interests": ["writing", "stationery"]},
        {"en": "A monthly playlist printed as a card", "ar": "كارت بلاي ليست الشهر", "why_en": "Costs almost nothing and proves you listened to what they like.", "why_ar": "تكلفته تقريبًا صفر وبتثبت إنك سمعت اللي بيحبه.", "share": 0.1, "interests": ["music"]},
        {"en": "A guitar pick set with a tin", "ar": "طقم ريشات جيتار في علبة", "why_en": "Players lose them constantly, so a set is genuinely useful.", "why_ar": "العازفين بيضيعوها باستمرار، فالطقم مفيد فعلًا.", "share": 0.15, "interests": ["music"]},
        {"en": "A game controller grip case", "ar": "جراب لدراع الجيمز", "why_en": "Protects the thing they use most and costs less than replacing it.", "why_ar": "بيحمي الحاجة اللي بيستخدمها أكتر وبيتكلف أقل من إنه يشتري غيرها.", "share": 0.4, "interests": ["gaming", "tech"]},
        {"en": "A deck of a card game for two", "ar": "لعبة كوتشينة للاتنين", "why_en": "It is really a gift of an evening together, not an object.", "why_ar": "في الحقيقة دي هدية ليلة تقعدوا فيها مع بعض، مش غرض.", "share": 0.35, "interests": ["gaming", "home"]},
        {"en": "A wool beanie", "ar": "طاقية صوف", "why_en": "Gets worn all winter, needs no size guessing, and never feels like too much.", "why_ar": "بتتلبس طول الشتا، مش محتاجة تعرف مقاس، ومش بتبان زيادة.", "share": 0.4, "interests": ["fashion"]},
        {"en": "A pair of good socks", "ar": "شراب محترم", "why_en": "The most underrated gift: everyone uses them and nobody buys the good ones.", "why_ar": "أكتر هدية مش مقدّرة: الكل بيستخدمها ومحدش بيشتري النوع الكويس.", "share": 0.3, "interests": ["fashion"]},
        {"en": "A lip balm and hand cream pair", "ar": "بلسم شفايف وكريم إيد", "why_en": "Small, used daily, and easy to keep in a bag.", "why_ar": "صغيرين، بيتستخدموا يوميًا، وسهل يفضلوا في الشنطة.", "share": 0.3, "interests": ["beauty", "wellness"]},
        {"en": "A bath salt jar", "ar": "برطمان ملح حمام", "why_en": "It gives them a reason to stop for half an hour, which is the actual gift.", "why_ar": "بيديهم حجة يوقفوا نص ساعة، ودي الهدية الحقيقية.", "share": 0.3, "interests": ["wellness", "home"]},
        {"en": "A chew toy and a bag of treats", "ar": "لعبة عضاضة وكيس treats", "why_en": "For a pet owner, the pet's happiness is their happiness.", "why_ar": "لصاحب حيوان، فرحة الحيوان هي فرحته.", "share": 0.3, "interests": ["pets"]},
        {"en": "A catnip toy set", "ar": "طقم ألعاب كات نيب", "why_en": "Cheap, and it buys them ten minutes of comedy at home.", "why_ar": "رخيص، وبيجيب لهم عشر دقايق ضحك في البيت.", "share": 0.2, "interests": ["pets"]},
        {"en": "A set of cookie cutters", "ar": "طقم قطاعات بسكويت", "why_en": "For someone who bakes, it is the excuse to make something this weekend.", "why_ar": "للي بيخبز، دي الحجة إنه يعمل حاجة الويكند ده.", "share": 0.3, "interests": ["baking", "kitchen"]},
        {"en": "A vanilla and cinnamon spice kit", "ar": "طقم توابل فانيليا وقرفة", "why_en": "Small jars of good spice change every cake they make for a year.", "why_ar": "برطمانات صغيرة من توابل كويسة بتغيّر كل كيكة هيعملها لمدة سنة.", "share": 0.35, "interests": ["baking", "kitchen"]},
        {"en": "A pair of gardening gloves", "ar": "جوانتي زراعة", "why_en": "The gardener's hands are the first thing that suffers, and nobody gifts gloves.", "why_ar": "إيد اللي بيزرع أول حاجة تتعب، ومحدش بيهدي جوانتي.", "share": 0.35, "interests": ["plants", "outdoors"]},
        {"en": "A folding picnic blanket", "ar": "بطانية بيك نيك بتتقفل", "why_en": "It makes a normal weekend into a plan, which is better than another object.", "why_ar": "بتحوّل ويكند عادي لخطة، وده أحسن من غرض كمان.", "share": 0.55, "interests": ["outdoors", "travel"]},
        {"en": "A refillable water bottle", "ar": "زجاجة مية تتعمر", "why_en": "Used daily, saves money, and quietly fits anyone's routine.", "why_ar": "بتتستخدم يوميًا، بتوفّر فلوس، وبتدخل في روتين أي حد بهدوء.", "share": 0.4, "interests": ["fitness", "outdoors"]},
        {"en": "A pack of good AA batteries and a torch", "ar": "باك بطاريات وكشاف صغير", "why_en": "The gift nobody asks for and everybody needs at 9pm in a power cut.", "why_ar": "هدية محدش بيطلبها وكلنا بنحتاجها ٩ بالليل وقت ما النور يقطع.", "share": 0.3, "interests": ["home", "tech"]},
        {"en": "A recipe notebook to fill in", "ar": "نوتبوك وصفات يتكتب فيه", "why_en": "It asks them to write their own food down, which is a compliment.", "why_ar": "بيطلب منهم يكتبوا أكلهم، وده مجاملة.", "share": 0.25, "interests": ["kitchen", "writing"]},
        {"en": "A yoga strap and block", "ar": "حزام وبلوك يوجا", "why_en": "The two things beginners borrow every class and never own.", "why_ar": "الحاجتين اللي المبتدئ بيستلفهم كل حصة وعمره ما بيشتريهم.", "share": 0.45, "interests": ["yoga", "fitness"]},
        {"en": "A small tool kit for the drawer", "ar": "طقم عدّة صغير للدرج", "why_en": "It turns a small household disaster into a five-minute fix.", "why_ar": "بيحوّل مصيبة صغيرة في البيت لإصلاح خمس دقايق.", "share": 0.6, "interests": ["diy", "home"]},
    ],
    "mid": [
        {"en": "A hand grinder for coffee", "ar": "مطحنة قهوة يدوية", "why_en": "Grinding fresh is the step that actually changes the taste, and a coffee person notices it on the first cup.", "why_ar": "الطحن الطازة هو الخطوة اللي بتغيّر الطعم فعلًا، وبيبان من أول فنجان.", "share": 0.55, "interests": ["coffee"]},
        {"en": "A three-month bean subscription", "ar": "اشتراك بُن لمدة ٣ شهور", "why_en": "It arrives every month, so the gift keeps showing up long after the day.", "why_ar": "بيوصل كل شهر، فالهدية بتفضل تظهر بعد المناسبة بفترة طويلة.", "share": 0.85, "interests": ["coffee"]},
        {"en": "A specialty coffee brewing kit", "ar": "طقم تحضير قهوة مختصة", "why_en": "Dripper, filters and a cup together give them a hobby rather than an object.", "why_ar": "القطّارة والفلتر والكوب مع بعض بيدّوه هواية مش غرض.", "share": 0.75, "interests": ["coffee", "kitchen"]},
        {"en": "A hardcover edition of a book they love", "ar": "نسخة هارد كوفر من كتاب بيحبه", "why_en": "Replacing a paperback they love with the edition it deserves is a very personal gift.", "why_ar": "إنك تبدّل نسخة ورقية بيحبها بالطبعة اللي تستاهلها، ده اهداء شخصي جدًا.", "share": 0.45, "interests": ["books"]},
        {"en": "A bookshop voucher and a note of three titles", "ar": "فاتورة مكتبة + ترشيح ٣ كتب", "why_en": "You give the choice and the taste at once, which is the hard part.", "why_ar": "بتدي الاختيار والذوق في نفس الوقت، وده الجزء الصعب.", "share": 0.6, "interests": ["books"]},
        {"en": "A set of three cookbooks by cuisine", "ar": "٣ كتب طبخ لمطابخ مختلفة", "why_en": "It turns 'what do we cook' into a month of plans.", "why_ar": "بيحوّل سؤال «نطبخ إيه» لخطط شهر كامل.", "share": 0.75, "interests": ["kitchen", "baking"]},
        {"en": "A cast iron pan", "ar": "حلة حديد زهر", "why_en": "The one pan people keep for thirty years and cook everything in.", "why_ar": "الحلة الوحيدة اللي بتفضل مع الواحد ٣٠ سنة وبيطبخ فيها كل حاجة.", "share": 0.65, "interests": ["kitchen"]},
        {"en": "A chef's knife with a sharpening stone", "ar": "سكينة شيف مع حجر سن", "why_en": "A blunt knife is the real reason cooking feels like work.", "why_ar": "السكينة التلم هي السبب الحقيقي إن الطبخ بيحسسك إنه شقا.", "share": 0.7, "interests": ["kitchen"]},
        {"en": "A digital kitchen scale", "ar": "ميزان مطبخ ديجيتال", "why_en": "Baking stops being guesswork the moment they have one.", "why_ar": "الخبز بيبطّل تخمين في اللحظة اللي يكون فيها ميزان.", "share": 0.35, "interests": ["baking", "kitchen"]},
        {"en": "A set of glass storage jars", "ar": "طقم برطمانات تخزين زجاج", "why_en": "It fixes a daily annoyance and makes the shelf look like someone cares.", "why_ar": "بيحل إزعاج يومي وبيخلي الرف شكله حد مهتم.", "share": 0.5, "interests": ["kitchen", "home"]},
        {"en": "A weighted blanket", "ar": "بطانية تقيلة", "why_en": "For someone who does not sleep well, it is the gift they would never justify buying.", "why_ar": "لحد نومه مش مظبوط، دي الهدية اللي عمره ما هيبرّر شراها.", "share": 0.85, "interests": ["wellness", "home"]},
        {"en": "A good pillow", "ar": "مخدة كويسة", "why_en": "Everyone has a bad pillow and nobody replaces it.", "why_ar": "كلنا عندنا مخدة وحشة ومحدش بيغيّرها.", "share": 0.7, "interests": ["wellness", "home"]},
        {"en": "A desk lamp with warm light", "ar": "أباجورة مكتب بنور دافي", "why_en": "It changes eight hours of their day and looks after their eyes.", "why_ar": "بتغيّر ٨ ساعات من يومه وبتريّح عينه.", "share": 0.6, "interests": ["home", "tech", "learning"]},
        {"en": "A mechanical keyboard", "ar": "كيبورد ميكانيكال", "why_en": "For anyone who types all day, it is the upgrade they feel every hour.", "why_ar": "لأي حد بيكتب طول اليوم، ده التطوير اللي بيحسه كل ساعة.", "share": 0.85, "interests": ["tech", "writing"]},
        {"en": "A wireless charging stand", "ar": "ستاند شحن لاسلكي", "why_en": "It removes one small daily annoyance, which is what good gifts do.", "why_ar": "بيشيل إزعاج صغير يومي، وده اللي بتعمله الهدايا الكويسة.", "share": 0.5, "interests": ["tech"]},
        {"en": "Noise-cancelling earbuds", "ar": "إيربودز بعزل ضجيج", "why_en": "For a commuter or an open-plan office, silence is the actual present.", "why_ar": "لحد بيسافر كل يوم أو شغال في أوضة مفتوحة، السكوت هو الهدية الحقيقية.", "share": 0.9, "interests": ["tech", "music"]},
        {"en": "A small Bluetooth speaker", "ar": "سبيكر بلوتوث صغير", "why_en": "It turns any kitchen or balcony into a place people want to sit.", "why_ar": "بيحوّل أي مطبخ أو بلكونة لمكان الناس بتحب تقعد فيه.", "share": 0.65, "interests": ["music", "home"]},
        {"en": "A record or a vinyl of an album they love", "ar": "أسطوانة ألبوم بيحبه", "why_en": "It makes a favourite album into something they can hold.", "why_ar": "بيحوّل ألبوم مفضل لحاجة يقدر يمسكها في إيده.", "share": 0.6, "interests": ["music"]},
        {"en": "A pair of running shoes for their distance", "ar": "جزمه ركض مناسبة لمسافته", "why_en": "A runner replaces shoes on a schedule, so this is a gift they will actually use up.", "why_ar": "الجري بيتطلب تغيير جزمه بانتظام، فدي هدية هتتستخدم لآخر نفس.", "share": 0.9, "interests": ["fitness", "sports"]},
        {"en": "A fitness tracker", "ar": "ساعة تتبع لياقة", "why_en": "It gives a goal-oriented person numbers to chase, which is what motivates them.", "why_ar": "بتدي اللي بيحب الأهداف أرقام يجري وراها، وده اللي بيحركه.", "share": 0.85, "interests": ["fitness", "tech"]},
        {"en": "A yoga mat that does not slip", "ar": "مات يوجا مش بيزحلق", "why_en": "The cheap mat is why people stop going; a good one is an invitation.", "why_ar": "المات الرخيص هو سبب إن الناس بتسيب؛ الكويس دعوة.", "share": 0.55, "interests": ["yoga", "fitness"]},
        {"en": "A small camera bag", "ar": "شنطة كاميرا صغيرة", "why_en": "For a photographer it means the camera leaves the house more often.", "why_ar": "بالنسبة للمصور معناها إن الكاميرا هتخرج من البيت أكتر.", "share": 0.7, "interests": ["photography", "travel"]},
        {"en": "A 50mm prime lens", "ar": "عدسة ٥٠ مم ثابتة", "why_en": "The one lens that changes how a beginner sees, and it fits most bodies.", "why_ar": "العدسة اللي بتغيّر نظر المبتدئ، وبتناسب أغلب الكاميرات.", "share": 0.9, "interests": ["photography"]},
        {"en": "A framed print of a photo they took", "ar": "برنت مأطّر لصورة هو صوّرها", "why_en": "You are telling them their work is worth a wall, which no object can say.", "why_ar": "إنت بتقولهم إن شغلهم يستاهل حيطة، ومفيش غرض بيقول كده.", "share": 0.55, "interests": ["photography", "art", "home"]},
        {"en": "A big potted plant with a proper stand", "ar": "نبتة كبيرة على ستاند", "why_en": "It changes a corner of the flat, not just a shelf.", "why_ar": "بتغيّر ركنة في الشقة مش رف بس.", "share": 0.7, "interests": ["plants", "home"]},
        {"en": "A set of good gardening tools", "ar": "طقم عدّة زراعة محترم", "why_en": "The upgrade a gardener keeps saying they will buy next year.", "why_ar": "التطوير اللي المزارع بيقول كل سنة إنه هيجيبه السنة الجاية.", "share": 0.65, "interests": ["plants", "outdoors"]},
        {"en": "A weekend hiking daypack", "ar": "شنطة تريك يوم واحد", "why_en": "It makes the trip possible instead of theoretical.", "why_ar": "بتخلي الرحلة ممكنة بدل ما تفضل كلام.", "share": 0.8, "interests": ["outdoors", "travel", "fitness"]},
        {"en": "A pair of binoculars", "ar": "منظار ميدان", "why_en": "For a walker or a birdwatcher, it doubles what a normal walk gives them.", "why_ar": "للمشّاء أو اللي بيراقب الطيور، بيضاعف اللي بيتعمله المشي العادي.", "share": 0.85, "interests": ["outdoors"]},
        {"en": "A travel wallet with a passport pocket", "ar": "محفظة سفر بجيب للباسبور", "why_en": "For someone who travels, it removes a small panic at every airport.", "why_ar": "للي بيسافر، بتشيل رهبة صغيرة في كل مطار.", "share": 0.45, "interests": ["travel"]},
        {"en": "A packing cube set", "ar": "طقم تنظيم الشنطة", "why_en": "It quietly fixes the messiest part of travelling.", "why_ar": "بيصلّح أكركب جزء في السفر بهدوء.", "share": 0.45, "interests": ["travel"]},
        {"en": "A board game for their group size", "ar": "لعبة بورد لعدد أصحابه", "why_en": "It gives a group a reason to meet again next week.", "why_ar": "بتدي الشلة سبب يتقابلوا تاني الأسبوع الجاي.", "share": 0.75, "interests": ["gaming", "home"]},
        {"en": "A gaming headset", "ar": "هيدست للجيمز", "why_en": "It upgrades the thing they spend their evenings doing.", "why_ar": "بتطوّر الحاجة اللي بيقضي فيها ليله.", "share": 0.85, "interests": ["gaming", "tech"]},
        {"en": "A retro console with two controllers", "ar": "كونسول ريترو بذراعين", "why_en": "It is really a gift of a night with the person who grew up with it.", "why_ar": "في الحقيقة هي هدية ليلة مع الشخص اللي اتربى على الجهاز ده.", "share": 0.9, "interests": ["gaming"]},
        {"en": "A watercolour starter set", "ar": "طقم بداية ألوان مائية", "why_en": "For a person who says they cannot draw, the materials are permission to try.", "why_ar": "لحد بيقول مش بيرسم، العدة نفسها إذن إنه يجرّب.", "share": 0.6, "interests": ["art"]},
        {"en": "A museum membership for a year", "ar": "عضوية متحف لسنة", "why_en": "It gives twelve Sundays of plans instead of one afternoon.", "why_ar": "بتدي ١٢ حد يوم خطط بدل بعد ضهر واحد.", "share": 0.9, "interests": ["art", "learning"]},
        {"en": "A workshop or class picked for them", "ar": "ورشة أو كورس مختار ليه", "why_en": "You are buying them the start of something, not an object to store.", "why_ar": "إنت بتشتريله بداية حاجة، مش غرض يتخزن.", "share": 0.85, "interests": ["learning", "art"]},
        {"en": "A leather notebook cover", "ar": "غلاف جلد للنوتبوك", "why_en": "It makes a habit feel worth keeping.", "why_ar": "بيخلي العادة تحس إنها تستاهل تفضل.", "share": 0.55, "interests": ["writing", "stationery"]},
        {"en": "A fountain pen with a converter", "ar": "قلم حبر مع كونفرتر", "why_en": "Writing by hand changes when the pen is good, and it lasts decades.", "why_ar": "الكتابة بالإيد بتتغير لما القلم يبقى كويس، وبيفضل عشرات السنين.", "share": 0.6, "interests": ["writing", "stationery"]},
        {"en": "A skincare set for their actual skin type", "ar": "طقم عناية بالبشرة لنوع بشرته", "why_en": "Picking the right type proves you looked, not just bought.", "why_ar": "اختيار النوع الصح بيثبت إنك بصّيت، مش اشتريت وخلاص.", "share": 0.75, "interests": ["beauty", "wellness"]},
        {"en": "A haircut or treatment voucher at their salon", "ar": "فاتورة حلاقة أو علاج في صالونهم", "why_en": "It is the treat they pay for grudgingly and enjoy every time.", "why_ar": "دي الحاجة اللي بيدفع فيها وهو متضايق وبيستمتع بيها كل مرة.", "share": 0.6, "interests": ["beauty"]},
        {"en": "A pet camera with a treat dispenser", "ar": "كاميرا للحيوان بتطلع treats", "why_en": "It answers the question every pet owner has at work.", "why_ar": "بترد على السؤال اللي كل صاحب حيوان بيسأله وهو في الشغل.", "share": 0.9, "interests": ["pets", "tech"]},
    ],
    "large": [
        {"en": "An espresso machine for the home", "ar": "ماكينة إسبريسو للبيت", "why_en": "It turns a daily £4 habit into a morning they own.", "why_ar": "بتحوّل عادة يومية بفلوس لمزاج بقى بتاعه.", "share": 0.85, "interests": ["coffee", "kitchen"]},
        {"en": "A coffee subscription with a grinder", "ar": "اشتراك قهوة مع مطحنة", "why_en": "The pair removes every excuse for a bad cup at home.", "why_ar": "الاتنين مع بعض بيشيلوا أي حجة لفنجان وحش في البيت.", "share": 0.9, "interests": ["coffee"]},
        {"en": "A barista course", "ar": "كورس باريستا", "why_en": "For someone who loves coffee, the skill outlasts the machine.", "why_ar": "للي بيحب القهوة، المهارة بتفضل أكتر من الماكينة.", "share": 0.8, "interests": ["coffee", "learning"]},
        {"en": "A signed or first edition of their favourite book", "ar": "نسخة موقّعة أو طبعة أولى لكتابه المفضل", "why_en": "It is the copy they would never buy themselves and never lend out.", "why_ar": "دي النسخة اللي عمره ما هيشتريها لنفسه وعمره ما هيسلفها لحد.", "share": 0.9, "interests": ["books"]},
        {"en": "A reading chair with a good lamp", "ar": "كرسي قراية مع أباجورة كويسة", "why_en": "You are building the corner where they disappear for an hour.", "why_ar": "إنت بتبني الركنة اللي بيغيب فيها ساعة.", "share": 0.95, "interests": ["books", "home"]},
        {"en": "A stand mixer", "ar": "عجانة استاند", "why_en": "The one machine that makes a baker's Sunday possible.", "why_ar": "الماكينة الوحيدة اللي بتخلي حد يوم الخبّاز ممكن.", "share": 0.95, "interests": ["baking", "kitchen"]},
        {"en": "A proper chef's knife set", "ar": "طقم سكاكين شيف", "why_en": "For someone who cooks for people, the tools change the food.", "why_ar": "للي بيطبخ لغيره، العدة بتغيّر الأكل.", "share": 0.8, "interests": ["kitchen"]},
        {"en": "A cooking class for two", "ar": "كلاس طبخ لاتنين", "why_en": "It is a gift of an evening together plus a skill they keep.", "why_ar": "هدية ليلة مع بعض + مهارة بتفضل.", "share": 0.9, "interests": ["kitchen", "learning"]},
        {"en": "A wine fridge for six bottles", "ar": "تلاجة نبيت لست زجاجات", "why_en": "For someone who hosts, it is the upgrade that makes hosting easy.", "why_ar": "لحد بيستضيف، ده التطوير اللي بيخلي الاستضافة سهلة.", "share": 0.95, "interests": ["wine", "kitchen"]},
        {"en": "A set of good glassware", "ar": "طقم كاسات محترم", "why_en": "Guests notice glasses before they notice the drink.", "why_ar": "الضيوف بياخدوا بالهم من الكاسات قبل المشروب.", "share": 0.75, "interests": ["wine", "home"]},
        {"en": "A weekend travel bag", "ar": "شنطة سفر ويكند", "why_en": "It is the bag people keep for a decade and take on every good trip.", "why_ar": "دي الشنطة اللي بتفضل عشر سنين وبتخرج في كل رحلة حلوة.", "share": 0.85, "interests": ["travel"]},
        {"en": "A carry-on that survives the hold", "ar": "شنطة كابين بتستحمل الشحن", "why_en": "It removes the one stress of every cheap flight.", "why_ar": "بتشيل التوتر الوحيد في كل رحلة اقتصادية.", "share": 0.9, "interests": ["travel"]},
        {"en": "A two-night hotel night for their anniversary", "ar": "ليلتين فندق في جوازهم", "why_en": "A memory is the only gift nobody already owns.", "why_ar": "الذكرى هي الهدية الوحيدة اللي محدش عنده نسخة منها.", "share": 0.95, "interests": ["travel", "wellness"]},
        {"en": "A proper camera body", "ar": "بودي كاميرا محترم", "why_en": "For someone who shoots every week, it is the ceiling they keep hitting.", "why_ar": "للي بيصوّر كل أسبوع، دي السقف اللي بيخبط فيه دايمًا.", "share": 0.95, "interests": ["photography"]},
        {"en": "A photography workshop with a working photographer", "ar": "ورشة تصوير مع مصور شغال", "why_en": "It buys them a way of seeing, not another lens.", "why_ar": "بتشتريله طريقة نظر، مش عدسة كمان.", "share": 0.85, "interests": ["photography", "learning"]},
        {"en": "A printer for their own photos", "ar": "طابعة لصوره", "why_en": "It closes the gap between taking photos and living with them.", "why_ar": "بتقفل الفرق بين إنك تصوّر وإنك تعيش مع الصور.", "share": 0.9, "interests": ["photography", "home"]},
        {"en": "A good pair of binoculars or a spotting scope", "ar": "منظار قوي أو تلسكوب صغير", "why_en": "It opens a whole hobby they can do on any walk.", "why_ar": "بتفتح هواية كاملة يقدر يعملها في أي مشية.", "share": 0.9, "interests": ["outdoors"]},
        {"en": "A tent for two", "ar": "خيمة لاتنين", "why_en": "It turns camping from an idea into a weekend plan.", "why_ar": "بتحوّل التخييم من فكرة لخطة ويكند.", "share": 0.9, "interests": ["outdoors", "travel"]},
        {"en": "A bicycle service and a proper lock", "ar": "صيانة عجلة وقفل محترم", "why_en": "The lock is what lets them leave the bike outside without fear.", "why_ar": "القفل هو اللي بيخليهم يسيبوا العجلة بره من غير خوف.", "share": 0.75, "interests": ["cycling", "outdoors"]},
        {"en": "A smart watch for their training", "ar": "ساعة ذكية للتمرين", "why_en": "It gives a goal person the data they actually chase.", "why_ar": "بتدي اللي بيحب الأهداف البيانات اللي بيجري وراها.", "share": 0.95, "interests": ["fitness", "tech"]},
        {"en": "A year at their gym or club", "ar": "اشتراك سنة في الجيم أو النادي", "why_en": "It removes the monthly excuse of not having paid yet.", "why_ar": "بيشيل حجة الشهرية اللي لسه مدفعتهاش.", "share": 0.9, "interests": ["fitness", "sports"]},
        {"en": "A physiotherapy session pack", "ar": "باك جلسات علاج طبيعي", "why_en": "For someone with a desk job and a bad back, it is care disguised as a gift.", "why_ar": "لحد شغال على مكتب وضهره بيتعب، دي رعاية في شكل هدية.", "share": 0.85, "interests": ["wellness", "fitness"]},
        {"en": "A spa day for two", "ar": "يوم سبا لاتنين", "why_en": "It is a whole day off, which nobody buys for themselves.", "why_ar": "يوم كامل إجازة، ومحدش بيشتريها لنفسه.", "share": 0.95, "interests": ["wellness", "beauty"]},
        {"en": "A professional massage course of six", "ar": "٦ جلسات مساج محترف", "why_en": "Six sessions is enough to actually fix something, unlike one.", "why_ar": "٦ جلسات كفاية إنهم يصلّحوا حاجة فعلًا، مش جلسة واحدة.", "share": 0.9, "interests": ["wellness"]},
        {"en": "A tailoring voucher for a made-to-measure shirt", "ar": "فاتورة خياط لقمیص على المقاس", "why_en": "A shirt cut for them is something they feel every time they wear it.", "why_ar": "القميص اللي على المقاس حاجة بيحسها كل مرة بيلبسها.", "share": 0.85, "interests": ["fashion"]},
        {"en": "A good leather jacket", "ar": "جاكيت جلد محترم", "why_en": "The piece people keep for fifteen years and hand down.", "why_ar": "القطعة اللي بتفضل ١٥ سنة وبتتورّث.", "share": 0.95, "interests": ["fashion"]},
        {"en": "A pair of good boots", "ar": "بوت محترم", "why_en": "Boots are the difference between walking a city and dragging through it.", "why_ar": "البوت هو الفرق بين إنك تتمشى في البلد أو تجرّ نفسك فيها.", "share": 0.9, "interests": ["fashion", "outdoors"]},
        {"en": "A good office chair", "ar": "كرسي مكتب محترم", "why_en": "Eight hours a day of their back, which is the most-used thing they own.", "why_ar": "٨ ساعات في اليوم من ضهره، وده أكتر حاجة بيستخدمها.", "share": 0.95, "interests": ["home", "tech", "wellness"]},
        {"en": "A large monitor for their desk", "ar": "شاشة كبيرة للمكتب", "why_en": "It changes how they work every single day, not just on weekends.", "why_ar": "بتغيّر طريقة شغله كل يوم، مش في الويكند بس.", "share": 0.9, "interests": ["tech"]},
        {"en": "A laptop backpack that protects properly", "ar": "شنطة لابتوب بتحمي بجد", "why_en": "One drop costs more than the bag, so it pays for itself.", "why_ar": "وقعة واحدة بتكلف أكتر من الشنطة، فبتدفع تمنها.", "share": 0.75, "interests": ["tech", "travel"]},
        {"en": "A digital piano with weighted keys", "ar": "بيانو ديجيتال بمفاتيح موزونة", "why_en": "Weighted keys are what make practice transfer to a real piano.", "why_ar": "المفاتيح الموزونة هي اللي بتخلي التمرين ينفع على بيانو حقيقي.", "share": 0.95, "interests": ["music", "learning"]},
        {"en": "A studio recording session", "ar": "جلسة تسجيل في استوديو", "why_en": "For someone who writes songs, hearing them properly is the whole dream.", "why_ar": "لحد بيكتب أغاني، إنه يسمعها مظبوطة هو الحلم كله.", "share": 0.95, "interests": ["music", "writing"]},
        {"en": "Concert tickets for the tour they mentioned", "ar": "تذاكر حفلة للتر اللي قال عليه", "why_en": "It proves you listened months ago, which is worth more than the ticket.", "why_ar": "بثبت إنك سمعته من شهور، وده أغلى من التذكرة.", "share": 0.8, "interests": ["music"]},
        {"en": "A games console", "ar": "كونسول ألعاب", "why_en": "The one purchase a gamer keeps postponing for the family budget.", "why_ar": "الحاجة الوحيدة اللي الجيمر بيأجلها لميزانية البيت.", "share": 0.95, "interests": ["gaming"]},
        {"en": "A racing wheel and pedals", "ar": "دركسيون ودواسات", "why_en": "It turns the game they already love into a different experience.", "why_ar": "بيحوّل اللعبة اللي بيحبها لتجربة تانية خالص.", "share": 0.9, "interests": ["gaming"]},
        {"en": "A workshop with an artist they follow", "ar": "ورشة مع فنان بيتابعه", "why_en": "Access to the person is the part money usually cannot buy.", "why_ar": "الوصول للشخص نفسه هو الجزء اللي الفلوس عادةً مش بتجيبه.", "share": 0.85, "interests": ["art", "learning"]},
        {"en": "An original small artwork", "ar": "عمل فني صغير أصلي", "why_en": "An original is a different thing to live with than a print.", "why_ar": "الأصلي حاجة تانية تعيش معاها غير البرنت.", "share": 0.9, "interests": ["art", "home"]},
        {"en": "A course in the thing they keep talking about", "ar": "كورس في الحاجة اللي بيتكلم عنها دايمًا", "why_en": "It takes the thing they always mention and makes it real.", "why_ar": "بياخد الحاجة اللي بيذكرها كل مرة ويخليها حقيقية.", "share": 0.85, "interests": ["learning"]},
        {"en": "A professional portrait session", "ar": "جلسة تصوير بورتريه احترافية", "why_en": "Most people have no good photo of themselves; this fixes that for years.", "why_ar": "أغلب الناس مفيهاش صورة كويسة لنفسها؛ دي بتحل ده لسنين.", "share": 0.8, "interests": ["photography", "beauty"]},
        {"en": "A set of good knives and a board", "ar": "طقم سكاكين ولوح تقطيع", "why_en": "For a home cook, this is the upgrade that changes dinner every night.", "why_ar": "للطبّاخ البيتي، ده التطوير اللي بيغيّر العشا كل ليلة.", "share": 0.7, "interests": ["kitchen", "home"]},
    ],
}

BANDS = {"small": 20.0, "mid": 70.0}
CONFIRM_WORDS = ["تمام", "اوك", "أوك", "اوكي", "ماشي", "يلا", "ok", "okay", "yes", "sure", "confirm", "perfect"]


def is_arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def _match_currency(text: str) -> str | None:
    """Currency by whole-word match; the longest matched word wins.

    The old substring test made "le " match inside "couple", so "100 GBP ... a
    couple" came back as EGP. Whole-word matching keeps "le" for Egyptian pounds
    and lets "pound"/"gbp" win on their own.
    """
    low = text.lower()
    order = list(CURRENCY_WORDS)
    best: tuple[int, int, str] | None = None
    for idx, code in enumerate(order):
        for raw in CURRENCY_WORDS[code]:
            w = raw.strip().lower()
            if not w:
                continue
            if w.replace(" ", "").isalpha():
                hit = re.search(r"(?<![^\W\d_])" + re.escape(w) + r"(?![^\W\d_])", low) if False else re.search(
                    r"(?<![^\W\d_])" + re.escape(w) + r"(?![^\W\d_])", low)
            else:
                hit = re.search(re.escape(w), low)
            if not hit:
                continue
            cand = (len(w), -idx, code)
            if best is None or cand > best:
                best = cand
    return best[2] if best else None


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
    return amount, _match_currency(text)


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

# Units per USD, used only when the live FX table is empty. Approximate by
# design and refreshed whenever the live table loads; without this the band
# lookup collapsed to "mid" and every budget returned the same five ideas.
STATIC_USD_RATES: dict[str, float] = {
    "USD": 1.0, "EGP": 48.5, "EUR": 0.92, "GBP": 0.78, "SAR": 3.75,
    "AED": 3.67, "KWD": 0.31, "QAR": 3.64, "TRY": 34.5, "INR": 84.0,
    "CAD": 1.38, "AUD": 1.52, "JPY": 152.0,
}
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
    if rates:
        try:
            return amount * float(rates["rates"]["USD"])
        except Exception:
            pass
    static = STATIC_USD_RATES.get(currency)
    return (amount / static) if static else None


_RELATIONS: list[tuple[tuple[str, ...], str, str]] = [
    (("مراتي", "جوزي", "زوجتي", "زوجي", "wife", "husband"), "شريك حياتك", "your partner"),
    (("ماما", "أمي", "امي", "mother", "mum", "mom"), "ماما", "your mum"),
    (("بابا", "أبويا", "ابويا", "father", "dad"), "بابا", "your dad"),
    (("أختي", "اختي", "sister"), "أختك", "your sister"),
    (("أخويا", "اخويا", "brother"), "أخوك", "your brother"),
    (("صاحبي", "صحابي", "صديقي", "friend", "bestie"), "صاحبك", "your friend"),
    (("زميلي", "زميل", "coworker", "colleague", "co-worker"), "زميلك في الشغل", "your coworker"),
    (("جار", "neighbor", "neighbour"), "جارك", "your neighbour"),
    (("مديري", "boss", "manager"), "مديرك", "your boss"),
    (("ابني", "بنتي", "son", "daughter", "kid"), "ابنك", "your kid"),
    (("أستاذ", "teacher"), "مدرّسك", "your teacher"),
    (("جوزين", "عروسين", "couple"), "العروسين", "the couple"),
]


def _guess_recipient(text: str) -> tuple[str, str]:
    """Who the gift is for: an explicit relationship first, then their interest."""
    lowered = text.lower()
    for words, ar, en in _RELATIONS:
        if any(w in lowered for w in words):
            return ar, en
    for interest, words in INTEREST_WORDS.items():
        if any(w in lowered for w in words):
            label_ar = _INTEREST_LABEL_AR.get(interest)
            label_en = _INTEREST_LABEL_EN.get(interest)
            if label_ar and label_en:
                return label_ar, label_en
    return "حد قريب منك", "someone close to you"


_INTEREST_LABEL_AR = {
    "coffee": "حد بيحب القهوة", "tea": "حد بيحب الشاي", "books": "حد بيحب القراية",
    "writing": "حد بيكتب", "stationery": "حد بيحب الأدوات المكتبية", "kitchen": "حد بيحب الطبخ",
    "baking": "حد بيخبز", "chocolate": "حد بيحب الشوكولاتة", "wine": "حد بيحب المشروبات",
    "fitness": "حد بيهتم بالرياضة", "sports": "حد بيحب الرياضة", "yoga": "حد بيعمل يوجا",
    "wellness": "حد بيهتم براحته", "beauty": "حد بيهتم بالعناية", "fashion": "حد بيهتم باللبس",
    "travel": "حد بيسافر", "outdoors": "حد بيحب الطبيعة", "cycling": "حد بيركب عجلة",
    "photography": "حد بيصوّر", "music": "حد بيحب المزيكا", "gaming": "حد بيلعب جيمز",
    "tech": "حد بيحب التكنولوجيا", "art": "حد بيرسم", "learning": "حد بيحب يتعلم",
    "plants": "حد بيحب الزرع", "pets": "حد عنده حيوان", "kids": "طفل",
    "home": "حد بيهتم بالبيت", "diy": "حد بيصلّح بإيده", "cars": "حد بيحب العربيات",
    "movies": "حد بيحب السينما",
}
_INTEREST_LABEL_EN = {
    "coffee": "someone who loves coffee", "tea": "someone who drinks tea", "books": "someone who reads",
    "writing": "someone who writes", "stationery": "someone who loves stationery", "kitchen": "someone who cooks",
    "baking": "someone who bakes", "chocolate": "someone who loves chocolate", "wine": "someone who enjoys a drink",
    "fitness": "someone into fitness", "sports": "a sports fan", "yoga": "someone who does yoga",
    "wellness": "someone who looks after themselves", "beauty": "someone into skincare", "fashion": "someone into clothes",
    "travel": "someone who travels", "outdoors": "someone who loves the outdoors", "cycling": "someone who cycles",
    "photography": "someone who takes photos", "music": "someone who loves music", "gaming": "a gamer",
    "tech": "someone into tech", "art": "someone who draws", "learning": "someone who loves learning",
    "plants": "someone who gardens", "pets": "a pet owner", "kids": "a kid",
    "home": "someone who cares about their home", "diy": "someone who fixes things", "cars": "a car person",
    "movies": "someone who loves films",
}


def _guess_occasion(text: str) -> tuple[str, str]:
    """Most specific occasion wins: Mother's Day is not Christmas, a baby is not Eid."""
    lowered = text.lower()
    rules: list[tuple[tuple[str, ...], str, str]] = [
        (("عيد ميلاد", "birthday", "بِيرثداي", "birth day"), "عيد ميلاد", "birthday"),
        (("عيد الأم", "عيد الام", "mother's day", "mothers day"), "عيد الأم", "Mother's Day"),
        (("عيد الأب", "عيد الاب", "father's day", "fathers day"), "عيد الأب", "Father's Day"),
        (("خطوبة", "engagement"), "خطوبة", "engagement"),
        (("زفاف", "فرح", "جواز", "wedding"), "فرح", "wedding"),
        (("مولود", "بيبي", "newborn", "new baby", "baby shower"), "مولود جديد", "a new baby"),
        (("تخرج", "graduation"), "تخرج", "graduation"),
        (("كريسماس", "christmas", "xmas"), "كريسماس", "Christmas"),
        (("رمضان", "ramadan"), "رمضان", "Ramadan"),
        (("عيد", "eid"), "عيد", "Eid"),
        (("ترقية", "promotion", "new job", "شغل جديد"), "مناسبة شغل", "a work milestone"),
        (("شكر", "thank you", "thanks"), "شكر", "a thank-you"),
    ]
    for words, ar, en in rules:
        if any(w in lowered for w in words):
            return ar, en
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
    "coffee": ["قهوة", "coffee", "كافيين", "espresso", "فنجان", "بن "],
    "tea": ["شاي", "tea", "أعشاب", "herbal"],
    "books": ["كتاب", "قراية", "قراءة", "book", "reading", "رواية", "مكتبة"],
    "writing": ["كتابة", "writing", "كاتب", "writer", "دفتر", "journal"],
    "stationery": ["أقلام", "قلم", "pen", "stationery", "نوتبوك", "notebook"],
    "kitchen": ["مطبخ", "طبخ", "cook", "kitchen", "أكل", "chef", "وصفات"],
    "baking": ["خبز", "حلويات", "baking", "bake", "كيك", "cake", "معجنات"],
    "chocolate": ["شوكولاتة", "chocolate", "شيكولاتة", "كاكاو", "cocoa"],
    "wine": ["نبيت", "wine", "بيرة", "beer", "مشروبات"],
    "fitness": ["رياضة", "جيم", "gym", "sport", "تمرين", "workout", "fitness"],
    "sports": ["كورة", "football", "soccer", "ماتش", "match", "رياضة"],
    "yoga": ["يوجا", "yoga", "تأمل", "meditation", "stretch"],
    "wellness": ["صحة", "wellness", "نوم", "sleep", "استرخاء", "relax", "سبا", "spa"],
    "beauty": ["بشرة", "skincare", "مكياج", "makeup", "شعر", "hair", "عطر", "perfume"],
    "fashion": ["لبس", "موضة", "fashion", "clothes", "هoodie", "شوز", "shoes", "جاكيت"],
    "travel": ["سفر", "travel", "trip", "رحلات", "مطار", "airport", "فندق", "hotel"],
    "outdoors": ["طبيعة", "outdoors", "تخييم", "camping", "هايكنج", "hiking", "مشي", "walk"],
    "cycling": ["عجلة", "bike", "cycling", "دراجة", "bicycle"],
    "photography": ["تصوير", "كاميرا", "photo", "camera", "photography", "صور"],
    "music": ["مزيكا", "موسيقى", "music", "جيتار", "guitar", "أغاني", "songs", "حفلة", "concert"],
    "gaming": ["جيمز", "ألعاب", "gaming", "game", "playstation", "xbox", "بلايستيشن"],
    "tech": ["تكنولوجيا", "tech", "كمبيوتر", "computer", "لابتوب", "laptop", "موبايل", "phone", "جاجت", "gadget"],
    "art": ["رسم", "art", "لوحة", "painting", "تصميم", "design", "ألوان"],
    "learning": ["تعلم", "learning", "كورس", "course", "ورشة", "workshop", "لغة", "language"],
    "plants": ["زرع", "نبات", "plant", "plants", "حديقة", "garden", "gardening", "بلكونة"],
    "pets": ["كلب", "dog", "قطة", "cat", "pet", "حيوان", "عصافير"],
    "kids": ["طفل", "kids", "أطفال", "baby", "لعبة أطفال", "مولود"],
    "home": ["بيت", "home", "أوضة", "room", "ديكور", "decor", "مطبخ"],
    "diy": ["diy", "نجارة", "woodwork", "عدة", "tools", "إصلاح", "fix"],
    "cars": ["عربية", "car", "سيارة", "موتوسيكل", "motorcycle"],
    "movies": ["سينما", "cinema", "فيلم", "movie", "مسلسل", "series"],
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


INTEREST_EXTRAS: dict[str, dict[str, list[dict[str, Any]]]] = {}


def _tag_catalogue() -> None:
    for band_items in CATALOGUE.values():
        for row in band_items:
            blob = (str(row.get("ar", "")) + " " + str(row.get("en", ""))).lower()
            tags = [k for k, words in INTEREST_WORDS.items() if any(w in blob for w in words)]
            if tags and not row.get("interests"):
                row["interests"] = tags


_tag_catalogue()

INTEREST_FAMILY: dict[str, set[str]] = {
    "coffee": {"coffee", "tea", "kitchen", "chocolate"},
    "tea": {"tea", "coffee", "wellness"},
    "books": {"books", "writing", "stationery", "learning"},
    "writing": {"writing", "books", "stationery"},
    "stationery": {"stationery", "writing", "books", "art"},
    "kitchen": {"kitchen", "baking", "home", "wine"},
    "baking": {"baking", "kitchen", "chocolate"},
    "chocolate": {"chocolate", "baking", "kitchen"},
    "wine": {"wine", "kitchen", "home"},
    "fitness": {"fitness", "sports", "wellness", "yoga", "outdoors"},
    "sports": {"sports", "fitness", "outdoors"},
    "yoga": {"yoga", "wellness", "fitness"},
    "wellness": {"wellness", "beauty", "yoga", "fitness", "home"},
    "beauty": {"beauty", "wellness", "fashion"},
    "fashion": {"fashion", "beauty", "travel"},
    "travel": {"travel", "outdoors", "tech", "fashion"},
    "outdoors": {"outdoors", "travel", "fitness", "plants", "cycling"},
    "cycling": {"cycling", "outdoors", "fitness"},
    "photography": {"photography", "art", "tech", "travel"},
    "music": {"music", "gaming", "tech", "art"},
    "gaming": {"gaming", "tech", "music"},
    "tech": {"tech", "gaming", "photography", "home", "music"},
    "art": {"art", "photography", "writing", "home", "stationery"},
    "learning": {"learning", "books", "art"},
    "plants": {"plants", "outdoors", "home", "kitchen"},
    "pets": {"pets", "home"},
    "kids": {"kids", "home", "learning"},
    "home": {"home", "kitchen", "plants", "wellness", "art"},
    "diy": {"diy", "home", "tech"},
    "cars": {"cars", "tech", "outdoors"},
    "movies": {"movies", "music", "home"},
}


def order_items(band: str, text: str, count: int = 5) -> list[dict[str, Any]]:
    """Five ideas for the band: at least three from the stated interest (or its
    closest family), the rest rotated by the input itself so two different
    people never get the same five. Same input always returns the same five.
    """
    base = CATALOGUE[band]
    interests = _interests(text)
    wanted = set(interests)
    for interest in interests:
        wanted |= INTEREST_FAMILY.get(interest, set())
    seed = int(hashlib.sha256((text or "").strip().lower().encode("utf-8")).hexdigest()[:12], 16)

    exact = [r for r in base if set(r.get("interests", ())) & set(interests)]
    primary = set(interests[:1]) | INTEREST_FAMILY.get(interests[0], set()) if interests else set()
    near_primary = [r for r in base if r not in exact and set(r.get("interests", ())) & primary]
    near = [r for r in base if r not in exact and r not in near_primary
            and set(r.get("interests", ())) & wanted] + near_primary
    rest = [r for r in base if r not in exact and r not in near]

    def rot(rows: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
        if not rows:
            return []
        k %= len(rows)
        return rows[k:] + rows[:k]

    picked = rot(exact, seed)[:3]
    if len(picked) < 3:
        picked += rot(near, seed)[: 3 - len(picked)]
    need = count - len(picked)
    if need > 0:
        picked += rot(rest, seed // 7)[:need]
    return picked[:count]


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

# The share Worker only accepts these five currencies; anything else would fail
# its validation and silently cost the user their share link.
WORKER_CURRENCIES = {"EGP", "USD", "EUR", "SAR", "AED"}

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
AR_CURRENCY = {"EGP": "ج.م", "USD": "دولار", "EUR": "يورو", "GBP": "إسترليني", "SAR": "ريال", "AED": "درهم",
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
    if not SHARE_BASE or not SHARE_KEY:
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
    except Exception as exc:  # noqa: BLE001 - never break the reply
        _log.warning("share link failed: %s: %s", type(exc).__name__, exc)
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
    """Custom interactive card: three short lines per idea, no badges."""
    occ = ("من غير مناسبة محددة" if occasion == "مناسبة عادية" else occasion) if ar else occasion
    header = "٥ أفكار هدية" if ar else "5 Gift Ideas"
    if ar:
        sub = f"{recipient} · {occ} · ميزانية {_money(amount, currency, True)}"
    else:
        sub = f"{recipient} · {occ} · budget {_money(amount, currency, False)}"
    if usd is not None and currency != "USD":
        sub += f" · ≈ ${usd:,.2f}"

    blocks: list[dict[str, Any]] = [
        {"type": "heading", "value": header, "level": 1},
        {"type": "text", "value": sub, "style": "muted"},
    ]

    for i, row in enumerate(items, 1):
        price_txt = _money(amount * row["share"], currency, ar)
        name = row["ar"] if ar else row["en"]
        if ar:
            note = (f"أحسن نسخة: {row.get('var_ar') or 'أشهر نسخة بتتباع'} · "
                    f"خلي بالك: {row.get('cau_ar') or 'اقرأ المراجعات قبل الشراء'}")
        else:
            note = (f"Best version: {row.get('var_en') or 'the best-reviewed one'} · "
                    f"watch out: {row.get('cau_en') or 'read the reviews first'}")
        blocks.append({
            "type": "group",
            "direction": "column",
            "gap": 1,
            "children": [
                {"type": "text", "value": f"{i}. {name} — {price_txt}", "style": "emphasis"},
                {"type": "text", "value": _reason(row, ar, recipient, occasion, price_txt,
                                                 _money(amount, currency, ar)), "style": "body"},
                {"type": "text", "value": note, "style": "muted"},
            ],
        })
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

    share_currency, share_amount = currency, amount
    if currency not in WORKER_CURRENCIES:
        converted = usd if usd is not None else _to_usd(amount, currency, None)
        if converted is not None:
            share_currency, share_amount = "USD", converted

    share_payload = {
        "lang": "ar" if ar else "en",
        "occasion": (_OCC["ar"] if ar else _OCC["en"])[:60],
        "budget": {"amount": round(share_amount, 2), "currency": share_currency},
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
    key = MS_INGEST_KEY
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
    if not MS_INGEST_KEY:
        ctx.logger.warning("Shipmas interaction counting disabled: MS_INGEST_KEY is not configured.")
    ctx.logger.info("BOOT-V11 gift-budget loaded")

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
        if not SHARE_KEY:
            raise SystemExit(
                "GB_SHARE_KEY is not set. The agent refuses to start without the share "
                "service key: the share link is part of the product, and a hardcoded "
                "fallback key must never be used again."
            )
        agent.run()

# Fixed customer messages for the moments we do not trust or cannot reach the AI.
# Used when the AI is down, when a reply fails a check, and when a voice note is unclear.
# The Arabic, Hindi and Urdu lines were machine-written; the Arabic and Urdu ones still need a native speaker's check.
# Also knows which alphabet a reply should be in, so Urdu is not answered in English letters.
import re

from . import config

SCRIPTS = {"arabic": r"[\u0600-\u06ff]", "devanagari": r"[\u0900-\u097f]", "latin": r"[A-Za-z]"}
USUAL_SCRIPT = {"en": "latin", "ar": "arabic", "ur": "arabic", "fa": "arabic", "hi": "devanagari", "mr": "devanagari",
                "ne": "devanagari"}

LOGGED = {
    "en": "Your request has been logged. Our service team will contact you to confirm.",
    "ar": "تم تسجيل طلبك. سيتواصل معك فريق الخدمة للتأكيد.",
    "hi": "आपका अनुरोध दर्ज कर लिया गया है। हमारी सर्विस टीम पुष्टि के लिए आपसे संपर्क करेगी।",
    "ur": "آپ کی درخواست درج کر لی گئی ہے۔ ہماری سروس ٹیم تصدیق کے لیے آپ سے رابطہ کرے گی۔",
}

UNCLEAR_VOICE = {
    "en": "Sorry, we could not make out the voice note. Please send it again or type the problem.",
    "ar": "عذرًا، لم نتمكن من فهم الرسالة الصوتية. يرجى إعادة إرسالها أو كتابة المشكلة نصًا.",
    "hi": "क्षमा करें, हम वॉइस नोट समझ नहीं पाए। कृपया दोबारा भेजें या समस्या लिखकर बताएं।",
    "ur": "معذرت، ہم وائس نوٹ سمجھ نہیں سکے۔ براہ کرم دوبارہ بھیجیں یا مسئلہ لکھ کر بتائیں۔",
}

UNCLEAR_PHOTO = {
    "en": "Sorry, we could not open the photo. Please send it again or type the problem.",
    "ar": "عذرًا، لم نتمكن من فتح الصورة. يرجى إعادة إرسالها أو كتابة المشكلة نصًا.",
    "hi": "क्षमा करें, हम फोटो खोल नहीं पाए। कृपया दोबारा भेजें या समस्या लिखकर बताएं।",
    "ur": "معذرت، ہم تصویر نہیں کھول سکے۔ براہ کرم دوبارہ بھیجیں یا مسئلہ لکھ کر بتائیں۔",
}

SAFETY = {
    "en": "For your safety: switch the equipment off at the isolator only if it is safe to do so, "
          "keep people away, and call our emergency line {line}. An emergency ticket has been logged.",
    "ar": "من أجل سلامتكم: أوقفوا تشغيل الجهاز من القاطع فقط إذا كان ذلك آمنًا، وأبعدوا الأشخاص عن المكان، "
          "واتصلوا بخط الطوارئ {line}. تم تسجيل بلاغ عاجل.",
    "hi": "आपकी सुरक्षा के लिए: अगर सुरक्षित हो तभी मशीन को आइसोलेटर से बंद करें, लोगों को दूर रखें "
          "और आपातकालीन नंबर {line} पर कॉल करें। आपातकालीन टिकट दर्ज कर लिया गया है।",
    "ur": "آپ کی حفاظت کے لیے: اگر محفوظ ہو تو ہی مشین کو آئسولیٹر سے بند کریں، لوگوں کو دور رکھیں "
          "اور ایمرجنسی نمبر {line} پر کال کریں۔ ہنگامی ٹکٹ درج کر لیا گیا ہے۔",
}

EMERGENCY = {
    "en": "Your request has been logged as an emergency and passed to our team now. "
          "You can also call our emergency line {line}.",
    "ar": "تم تسجيل طلبك كحالة طارئة وتحويله إلى فريقنا الآن. يمكنك أيضًا الاتصال بخط الطوارئ {line}.",
    "hi": "आपका अनुरोध आपातकालीन रूप में दर्ज कर हमारी टीम को अभी भेज दिया गया है। "
          "आप आपातकालीन नंबर {line} पर भी कॉल कर सकते हैं।",
    "ur": "آپ کی درخواست ہنگامی طور پر درج کر کے ابھی ہماری ٹیم کو بھیج دی گئی ہے۔ "
          "آپ ایمرجنسی نمبر {line} پر بھی کال کر سکتے ہیں۔",
}

VISIT_CONFIRMED = "Your service visit for ticket {ticket_id} is confirmed for {when} (Dubai time)."


def script_of(text):
    """The alphabet most of the letters are in, or None if there are no letters."""
    counts = {name: len(re.findall(pattern, text)) for name, pattern in SCRIPTS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else None


def typed_in_latin(text):
    """True for a real sentence in English letters ('compressor band ho gaya hai'), not just a serial or a name."""
    return script_of(text) == "latin" and len(re.findall(r"(?<![\w-])[A-Za-z]{2,}(?![\w-])", text)) >= 4


def reply_script(language, latest_text):
    """Which alphabet to reply in: the language's usual one, unless the customer types it in English letters."""
    if latest_text and typed_in_latin(latest_text):
        return "latin"
    return USUAL_SCRIPT.get(language)


def fixed(table, language, **values):
    text = table.get(language, table["en"])
    if language not in table and language != "en":
        text = f"{table['en']}\n{table['ar']}"
    return text.format(line=config.EMERGENCY_LINE, **values)

"""Multilingual message templates (English / Hindi / Odia).

Keys: "en", "hi", "or" (ISO 639-1 for Odia). Lineman.language "odia" -> "or",
"hindi" -> "hi".

# LLM-PLUG-IN POINT ----------------------------------------------------------
# `build_work_message()` is pure templating. To have an LLM write friendlier or
# context-aware instructions, call it here and fall back to the templates on error.
# ---------------------------------------------------------------------------
"""

LANG_CODE = {"odia": "or", "hindi": "hi", "english": "en"}
CODE_NAME = {"or": "odia", "hi": "hindi", "en": "english"}

# Buttons shown when a lineman links Telegram (or sends /language).
LANG_BUTTONS = {"ଓଡ଼ିଆ": "or", "हिन्दी": "hi", "English": "en"}
LANG_KEYBOARD = {"keyboard": [[{"text": t} for t in LANG_BUTTONS]], "resize_keyboard": True, "one_time_keyboard": True}
CHOOSE_LANGUAGE = ("ଦୟାକରି ଆପଣଙ୍କ ଭାଷା ବାଛନ୍ତୁ।\n"
                   "कृपया अपनी भाषा चुनें।\n"
                   "Please choose your language.\n\n"
                   "Work orders will come in this language, as text and voice.")


def lang_of(lineman: dict | None) -> str:
    """Language name for a lineman: the one he picked in Telegram, else his default."""
    if not lineman:
        return "english"
    return CODE_NAME.get(lineman.get("chat_lang") or "") or lineman.get("language") or "english"

VILLAGE_LOCAL = {
    "Khordha":  {"hi": "खोरधा",  "or": "ଖୋର୍ଦ୍ଧା"},
    "Balianta": {"hi": "बलियंता", "or": "ବାଲିଅନ୍ତା"},
    "Pipili":   {"hi": "पिपिली",  "or": "ପିପିଲି"},
    "Jatni":    {"hi": "जटनी",   "or": "ଜଟଣୀ"},
    "Tangi":    {"hi": "टांगी",   "or": "ଟାଙ୍ଗି"},
    "Begunia":  {"hi": "बेगुनिया", "or": "ବେଗୁନିଆ"},
    "Bolagarh": {"hi": "बोलगढ़",  "or": "ବୋଲଗଡ଼"},
    "Chandaka": {"hi": "चंदका",  "or": "ଚନ୍ଦକା"},
    # Bhubaneswar localities (local script so the text, and the voice reading it, sound natural)
    "Saheed Nagar": {"hi": "शहीद नगर", "or": "ଶହୀଦ ନଗର"},
    "Patia": {"hi": "पटिया", "or": "ପାଟିଆ"},
    "Chandrasekharpur": {"hi": "चंद्रशेखरपुर", "or": "ଚନ୍ଦ୍ରଶେଖରପୁର"},
    "Nayapalli": {"hi": "नयापल्ली", "or": "ନୟାପଲ୍ଲୀ"},
    "Old Town": {"hi": "ओल्ड टाउन", "or": "ପୁରୁଣା ସହର"},
    "Rasulgarh": {"hi": "रसूलगढ़", "or": "ରସୁଲଗଡ଼"},
    "Khandagiri": {"hi": "खंडगिरि", "or": "ଖଣ୍ଡଗିରି"},
    "Baramunda": {"hi": "बारामुंडा", "or": "ବରମୁଣ୍ଡା"},
    "Jaydev Vihar": {"hi": "जयदेव विहार", "or": "ଜୟଦେବ ବିହାର"},
    "Mancheswar": {"hi": "मंचेश्वर", "or": "ମଞ୍ଚେଶ୍ୱର"},
    "Ashok Nagar": {"hi": "अशोक नगर", "or": "ଅଶୋକ ନଗର"},
    "Ghatikia": {"hi": "घाटिकिया", "or": "ଘାଟିକିଆ"},
    "Sundarpada": {"hi": "सुंदरपदा", "or": "ସୁନ୍ଦରପଦା"},
    "Tamando": {"hi": "तमांडो", "or": "ତମାଣ୍ଡୋ"},
    "Dumduma": {"hi": "डुमडुमा", "or": "ଡୁମଡୁମା"},
    "Pokhariput": {"hi": "पोखरीपुट", "or": "ପୋଖରୀପୁଟ"},
    "Laxmisagar": {"hi": "लक्ष्मीसागर", "or": "ଲକ୍ଷ୍ମୀସାଗର"},
    "Bomikhal": {"hi": "बोमिखाल", "or": "ବୋମିଖାଲ"},
    "Palasuni": {"hi": "पलासुनी", "or": "ପଲାସୁଣି"},
    "VSS Nagar": {"hi": "वीएसएस नगर", "or": "ଭିଏସଏସ ନଗର"},
    "Acharya Vihar": {"hi": "आचार्य विहार", "or": "ଆଚାର୍ଯ୍ୟ ବିହାର"},
    "IRC Village": {"hi": "आईआरसी विलेज", "or": "ଆଇଆରସି ଭିଲେଜ"},
    "Bapuji Nagar": {"hi": "बापूजी नगर", "or": "ବାପୁଜୀ ନଗର"},
    "Kharavela Nagar": {"hi": "खारवेल नगर", "or": "ଖାରବେଳ ନଗର"},
    "Sailashree Vihar": {"hi": "शैलश्री विहार", "or": "ଶୈଳଶ୍ରୀ ବିହାର"},
    "Infocity": {"hi": "इन्फोसिटी", "or": "ଇନଫୋସିଟି"},
    "Nandankanan": {"hi": "नंदनकानन", "or": "ନନ୍ଦନକାନନ"},
    "Uttara": {"hi": "उत्तरा", "or": "ଉତ୍ତରା"},
    "Lingipur": {"hi": "लिंगीपुर", "or": "ଲିଙ୍ଗିପୁର"},
    "Gothapatna": {"hi": "गोठपटना", "or": "ଗୋଠପାଟଣା"},
    "Andharua": {"hi": "अंधारुआ", "or": "ଅନ୍ଧାରୁଆ"},
    "Damana": {"hi": "दमना", "or": "ଦମଣା"},
    "Raghunathpur": {"hi": "रघुनाथपुर", "or": "ରଘୁନାଥପୁର"},
    "Kalpana Square": {"hi": "कल्पना चौक", "or": "କଳ୍ପନା ଛକ"},
    "Sampur": {"hi": "सम्पुर", "or": "ସମ୍ପୁର"},
    "Jharpada": {"hi": "झारपड़ा", "or": "ଝାରପଡ଼ା"},
    "Satya Nagar": {"hi": "सत्य नगर", "or": "ସତ୍ୟ ନଗର"},
    "Bhimatangi": {"hi": "भीमटांगी", "or": "ଭୀମଟାଙ୍ଗି"},
    "Chintamaniswar": {"hi": "चिंतामणीश्वर", "or": "ଚିନ୍ତାମଣିଶ୍ୱର"},
    "Aiginia": {"hi": "आईगिनिया", "or": "ଆଇଗିଣିଆ"},
    "Jagamara": {"hi": "जगमारा", "or": "ଜଗମରା"},
    "Siripur": {"hi": "सिरीपुर", "or": "ସିରିପୁର"},
}

# What the lineman is told about the fault.
FAULT_TEXT = {
    "Moisture or low-energy discharge": {
        "en": "The oil seems to be absorbing moisture.",
        "hi": "तेल में नमी आ रही लगती है।",
        "or": "ତେଲରେ ଆର୍ଦ୍ରତା ପଶୁଥିବା ପରି ଲାଗୁଛି।"},
    "Overload": {
        "en": "It is overloaded and the oil is getting too hot.",
        "hi": "ट्रांसफॉर्मर ओवरलोड है और तेल बहुत गरम हो रहा है।",
        "or": "ଟ୍ରାନ୍ସଫର୍ମର ଓଭରଲୋଡ୍ ଅଛି ଏବଂ ତେଲ ବହୁତ ଗରମ ହେଉଛି।"},
    "Partial discharge": {
        "en": "There are signs of partial discharge (insulation breaking down).",
        "hi": "इन्सुलेशन खराब होने (पार्शियल डिस्चार्ज) के संकेत हैं।",
        "or": "ଇନସୁଲେସନ୍ ଖରାପ ହେବା (ପାର୍ସିଆଲ ଡିସଚାର୍ଜ) ର ସଙ୍କେତ ଅଛି।"},
    "Arcing": {
        "en": "There are signs of arcing inside the tank. Do not touch it while live.",
        "hi": "टैंक के अंदर आर्किंग के संकेत हैं। चालू हालत में न छुएँ।",
        "or": "ଟାଙ୍କି ଭିତରେ ଆର୍କିଂ ର ସଙ୍କେତ ଅଛି। ଚାଲୁ ଥିବା ବେଳେ ଛୁଅଁନ୍ତୁ ନାହିଁ।"},
    "Severe overheating": {
        "en": "There is a hot spot inside; the insulation is overheating.",
        "hi": "अंदर हॉट-स्पॉट है; इन्सुलेशन बहुत गरम हो रहा है।",
        "or": "ଭିତରେ ହଟ୍-ସ୍ପଟ୍ ଅଛି; ଇନସୁଲେସନ୍ ବହୁତ ଗରମ ହେଉଛି।"},
    "Moderate overheating": {
        "en": "The oil shows signs of overheating.",
        "hi": "तेल ज़्यादा गरम होने के संकेत दिखा रहा है।",
        "or": "ତେଲ ଅଧିକ ଗରମ ହେବାର ସଙ୍କେତ ଦେଖାଉଛି।"},
}
FAULT_TEXT["Under observation"] = {
    "en": "Some readings are abnormal; please inspect it.",
    "hi": "कुछ रीडिंग असामान्य हैं; कृपया जाँच करें।",
    "or": "କିଛି ରିଡିଂ ଅସ୍ୱାଭାବିକ ଅଛି; ଦୟାକରି ଯାଞ୍ଚ କରନ୍ତୁ।"}

# Tools / spares in three languages (English is also used on the work order).
TOOL_TEXT = {
    "New silica gel breather": {"hi": "नया सिलिका जेल ब्रीदर", "or": "ନୂଆ ସିଲିକା ଜେଲ ବ୍ରିଦର"},
    "Oil sample kit": {"hi": "तेल सैंपल किट", "or": "ତେଲ ନମୁନା କିଟ୍"},
    "Clamp meter": {"hi": "क्लैंप मीटर", "or": "କ୍ଲାମ୍ପ ମିଟର"},
    "Spare LT fuse set": {"hi": "अतिरिक्त LT फ्यूज़ सेट", "or": "ଅତିରିକ୍ତ LT ଫ୍ୟୁଜ୍ ସେଟ୍"},
    "IR thermometer": {"hi": "IR थर्मामीटर", "or": "IR ଥର୍ମୋମିଟର"},
    "Load balancing jumpers": {"hi": "लोड बैलेंसिंग जम्पर", "or": "ଲୋଡ୍ ବାଲାନ୍ସିଂ ଜମ୍ପର"},
    "Insulation resistance tester (Megger)": {"hi": "मेगर (इन्सुलेशन टेस्टर)", "or": "ମେଗର (ଇନସୁଲେସନ୍ ଟେଷ୍ଟର)"},
    "Spare HV bushing": {"hi": "अतिरिक्त HV बुशिंग", "or": "ଅତିରିକ୍ତ HV ବୁସିଂ"},
    "Cleaning cloth and solvent": {"hi": "सफाई कपड़ा और सॉल्वेंट", "or": "ସଫା କପଡ଼ା ଓ ସଲଭେଣ୍ଟ"},
    "Earthing / discharge rod": {"hi": "अर्थिंग रॉड", "or": "ଆର୍ଥିଂ ରଡ୍"},
    "Insulated gloves and PPE": {"hi": "इन्सुलेटेड दस्ताने और सुरक्षा उपकरण", "or": "ଇନସୁଲେଟେଡ୍ ଗ୍ଲୋଭସ୍ ଓ ସୁରକ୍ଷା ସାମଗ୍ରୀ"},
    "Spare tap-changer contacts": {"hi": "अतिरिक्त टैप-चेंजर कॉन्टैक्ट", "or": "ଅତିରିକ୍ତ ଟ୍ୟାପ୍-ଚେଞ୍ଜର କଣ୍ଟାକ୍ଟ"},
    "Transformer oil (top-up, 20 L)": {"hi": "ट्रांसफॉर्मर तेल (20 लीटर)", "or": "ଟ୍ରାନ୍ସଫର୍ମର ତେଲ (20 ଲିଟର)"},
    "Torque wrench and lugs": {"hi": "टॉर्क रिंच और लग", "or": "ଟର୍କ ରେଞ୍ଚ ଓ ଲଗ୍"},
}

WHEN = {
    "P1": {"en": "Today, as soon as possible,", "hi": "आज ही, जितनी जल्दी हो सके,", "or": "ଆଜି ହିଁ, ଯେତେ ଶୀଘ୍ର ସମ୍ଭବ,"},
    "P2": {"en": "Tomorrow morning", "hi": "कल सुबह", "or": "କାଲି ସକାଳେ"},
    "P3": {"en": "Within this week", "hi": "इसी हफ्ते", "or": "ଏହି ସପ୍ତାହ ଭିତରେ"},
}

# Bot replies.
REPLIES = {
    "welcome": {
        "en": "Namaskar {name}! You are linked to Bidyut Rakshak. Work orders will arrive here as text and voice. After a repair, send a photo of the work. Send /language to change language, /stop to unlink.",
        "hi": "नमस्कार {name}! आप बिद्युत रक्षक से जुड़ गए हैं। काम के आदेश यहीं लिखकर और आवाज़ में आएँगे। मरम्मत के बाद काम की फोटो भेजें। भाषा बदलने के लिए /language, अनलिंक के लिए /stop भेजें।",
        "or": "ନମସ୍କାର {name}! ଆପଣ ବିଦ୍ୟୁତ ରକ୍ଷକ ସହ ଯୋଡ଼ି ହୋଇଗଲେ। କାମ ଆଦେଶ ଏଠାରେ ଲେଖା ଓ ସ୍ୱର ଆକାରରେ ଆସିବ। ମରାମତି ପରେ କାମର ଫଟୋ ପଠାନ୍ତୁ। ଭାଷା ବଦଳାଇବାକୁ /language, ଅନଲିଙ୍କ ପାଇଁ /stop ପଠାନ୍ତୁ।"},
    "photo_received": {
        "en": "Photo received. Waiting for review.",
        "hi": "फोटो मिल गई। समीक्षा का इंतज़ार है।",
        "or": "ଫଟୋ ମିଳିଗଲା। ସମୀକ୍ଷା ପାଇଁ ଅପେକ୍ଷା କରୁଛି।"},
    "no_ticket": {
        "en": "No open ticket found for you.",
        "hi": "आपके लिए कोई खुला टिकट नहीं मिला।",
        "or": "ଆପଣଙ୍କ ପାଇଁ କୌଣସି ଖୋଲା ଟିକେଟ୍ ମିଳିଲା ନାହିଁ।"},
    "send_photo": {
        "en": "Thank you. Please send a photo of the repair.",
        "hi": "धन्यवाद। कृपया मरम्मत की फोटो भेजें।",
        "or": "ଧନ୍ୟବାଦ। ଦୟାକରି ମରାମତିର ଫଟୋ ପଠାନ୍ତୁ।"},
    "closed": {
        "en": "Ticket {wo} closed, thank you.",
        "hi": "टिकट {wo} बंद हो गया, धन्यवाद।",
        "or": "ଟିକେଟ୍ {wo} ବନ୍ଦ ହେଲା, ଧନ୍ୟବାଦ।"},
    "retake": {
        "en": "Photo not accepted for {wo}, please retake and send again.",
        "hi": "{wo} की फोटो स्वीकार नहीं हुई, कृपया दोबारा फोटो लेकर भेजें।",
        "or": "{wo} ର ଫଟୋ ଗ୍ରହଣ ହେଲା ନାହିଁ, ଦୟାକରି ପୁଣି ଫଟୋ ଉଠାଇ ପଠାନ୍ତୁ।"},
    "escalated": {
        "en": "{wo}: Sent to an engineer for review.",
        "hi": "{wo}: समीक्षा के लिए इंजीनियर को भेजा गया।",
        "or": "{wo}: ସମୀକ୍ଷା ପାଇଁ ଇଞ୍ଜିନିୟରଙ୍କ ପାଖକୁ ପଠାଗଲା।"},
    "stop_confirm": {
        "en": "Do you want to unlink this phone? You will stop receiving work orders. Tap YES to confirm or NO to stay linked.",
        "hi": "क्या आप इस फोन को अनलिंक करना चाहते हैं? आपको काम के आदेश मिलना बंद हो जाएगा। पुष्टि के लिए YES दबाएँ, जुड़े रहने के लिए NO।",
        "or": "ଆପଣ ଏହି ଫୋନ୍ ଅନଲିଙ୍କ କରିବାକୁ ଚାହାଁନ୍ତି କି? ଆପଣଙ୍କୁ ଆଉ କାମ ଆଦେଶ ଆସିବ ନାହିଁ। ନିଶ୍ଚିତ କରିବାକୁ YES ଦବାନ୍ତୁ, ଯୋଡ଼ି ରହିବାକୁ NO।"},
    "unlinked": {
        "en": "You are unlinked. No more work orders will come here. Thank you for your service! Press /start any time to join again.",
        "hi": "आप अनलिंक हो गए हैं। अब यहाँ काम के आदेश नहीं आएँगे। आपकी सेवा के लिए धन्यवाद! फिर से जुड़ने के लिए कभी भी /start दबाएँ।",
        "or": "ଆପଣ ଅନଲିଙ୍କ ହୋଇଗଲେ। ଏଠାକୁ ଆଉ କାମ ଆଦେଶ ଆସିବ ନାହିଁ। ଆପଣଙ୍କ ସେବା ପାଇଁ ଧନ୍ୟବାଦ! ପୁଣି ଯୋଡ଼ିବାକୁ ଯେକୌଣସି ସମୟରେ /start ଦବାନ୍ତୁ।"},
    "stop_cancelled": {
        "en": "OK, you are still linked. Work orders will keep coming here.",
        "hi": "ठीक है, आप जुड़े हुए हैं। काम के आदेश यहीं आते रहेंगे।",
        "or": "ଠିକ୍ ଅଛି, ଆପଣ ଯୋଡ଼ି ହୋଇ ରହିଛନ୍ତି। କାମ ଆଦେଶ ଏଠାକୁ ଆସୁଥିବ।"},
    "removed_by_supervisor": {
        "en": "Your phone was unlinked by the supervisor. No more work orders will come here. Press /start if you need to join again.",
        "hi": "सुपरवाइज़र ने आपका फोन अनलिंक कर दिया है। अब यहाँ काम के आदेश नहीं आएँगे। फिर से जुड़ने के लिए /start दबाएँ।",
        "or": "ସୁପରଭାଇଜର ଆପଣଙ୍କ ଫୋନ୍ ଅନଲିଙ୍କ କରିଛନ୍ତି। ଏଠାକୁ ଆଉ କାମ ଆଦେଶ ଆସିବ ନାହିଁ। ପୁଣି ଯୋଡ଼ିବାକୁ /start ଦବାନ୍ତୁ।"},
    "unknown_user": {
        "en": "Hello! I could not match you to a lineman. Send /start followed by your lineman ID, e.g. /start 1\n{roster}",
        "hi": "नमस्ते! आप किसी लाइनमैन से मेल नहीं खाए। अपना लाइनमैन ID लिखकर /start भेजें, जैसे /start 1\n{roster}",
        "or": "ନମସ୍କାର! ଆପଣଙ୍କୁ କୌଣସି ଲାଇନମ୍ୟାନ ସହ ମେଳ କରିପାରିଲୁ ନାହିଁ। /start ପରେ ଆପଣଙ୍କ ID ଲେଖି ପଠାନ୍ତୁ, ଯେପରି /start 1\n{roster}"},
}


def reply(key: str, language: str | None, **kw) -> str:
    """Bot reply in the language the lineman chose (Odia, Hindi or English)."""
    code = LANG_CODE.get(language or "", "en")
    return REPLIES[key][code].format(**kw)


def build_work_message(tx: dict, wo_number: str, fault: str, priority: str, tools: list[str]) -> dict:
    """Return {"en", "hi", "or"} instruction texts."""
    num = tx["id"].split("-")[-1].lstrip("0") or tx["id"]
    vil = tx["village"]
    ftext = FAULT_TEXT.get(fault, FAULT_TEXT["Under observation"])
    when = WHEN.get(priority, WHEN["P2"])
    t_hi = ", ".join(TOOL_TEXT.get(t, {}).get("hi", t) for t in tools)
    t_or = ", ".join(TOOL_TEXT.get(t, {}).get("or", t) for t in tools)
    en_items = [t if t[:2].isupper() else t[0].lower() + t[1:] for t in tools]
    t_en = en_items[0] if len(en_items) == 1 else ", ".join(en_items[:-1]) + " and " + en_items[-1]
    loc_hi = VILLAGE_LOCAL.get(vil, {}).get("hi", vil)
    loc_or = VILLAGE_LOCAL.get(vil, {}).get("or", vil)
    return {
        "en": (f"{when['en']} go to transformer {num} at {vil}. {ftext['en']} "
               f"Bring {t_en}. Work order {wo_number}. After the repair, send a photo here."),
        "hi": (f"{when['hi']} {loc_hi} में ट्रांसफॉर्मर {num} पर जाइए। {ftext['hi']} "
               f"साथ में {t_hi} ले जाइए। वर्क ऑर्डर {wo_number}। मरम्मत के बाद यहाँ फोटो भेजिए।"),
        "or": (f"{when['or']} {loc_or}ରେ ଟ୍ରାନ୍ସଫର୍ମର {num} କୁ ଯାଆନ୍ତୁ। {ftext['or']} "
               f"{t_or} ସାଙ୍ଗରେ ନିଅନ୍ତୁ। ୱର୍କ ଅର୍ଡର {wo_number}। ମରାମତି ପରେ ଏଠାରେ ଫଟୋ ପଠାନ୍ତୁ।"),
    }

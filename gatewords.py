"""The words on buttons and in questions that need the operator's yes (v10.2). Data for the approval gate (computeruse_core.pressed); the programs that
read controls (reflex_win.py, frontmac.py, webhands.py) ask here whether a button needs the question around it.

A button is judged by its own name, so words count here that are harmless in a sentence: "Replace", "Restart", "Transfer". The other languages are those
BUCS listens to (dictation.LANGUAGES). A word that is missing is no proof that a button is harmless: the AI's own words and the rules for keys are
judged as well, and Enter in a form asks whatever its button is called.
"""
from __future__ import annotations

import re


def clean(s: str) -> str:
    """A name as it is compared: straight apostrophes, one space, without "…", ">" or the shortcut behind it."""
    s = re.sub(r"\s+", " ", (s or "").replace("’", "'").replace("‘", "'")).strip()
    return re.sub(r"(?:\s*\((?:ctrl|alt|shift|⌘|cmd)?[^()]{0,14}\)|[\s.…:>»›→]+)$", "", s, flags=re.I) or s


def _is(*names: str) -> re.Pattern:
    return re.compile("(?:" + "|".join(names) + r")\Z", re.I)


def _has(*words: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + "|".join(words) + r")(?!\w)", re.I)


# "Yes" means nothing without the question it answers: with no question to be found, the gate asks
PLAIN = _is(r"ok(?:ay)?", r"yes(?: to all|, .{1,30})?", "continue(?: anyway)?", "confirm", "next", "proceed(?: anyway)?", "apply(?: to all)?", "accept", "done", "finish", "go", "agree", "allow", "submit",
            "save", "got it", "i understand", "I'm sure",
            "ja", "weiter", "fortfahren", "bestätigen", "zulassen", "übernehmen", "speichern", "oui", "continuer", "confirmer", "autoriser", "accepter", "s[íìi]", "aceptar", "continuar", "confirmar", "permitir",
            "sim", "avançar", "consenti", "conferma", "continua", "avanti", "doorgaan", "bevestigen", "toestaan", "да", "продолжить", "подтвердить", "разрешить", "так", "продовжити", "підтвердити", "tak", "dalej",
            "potwierdź", "evet", "devam(?: et)?", "onayla", "نعم", "متابعة", "تأكيد", "موافق", "بله", "تأیید", "ادامه", "כן", "אישור", "המשך", "是", "确定", "確定", "确认", "確認", "继续", "繼續", "允许", "允許", "はい", "続行", "許可",
            "예", "확인", "계속", "허용", "có", "tiếp tục", "xác nhận", "đồng ý", "ใช่", "ตกลง", "ดำเนินการต่อ", "ยืนยัน", "ya", "lanjutkan", "teruskan", "ndiyo", "endelea",
            "हाँ|हां", "ठीक(?: है)?", "जारी रखें", "पुष्टि करें", "अनुमति दें", "होय", "सुरू ठेवा", "అవును", "సరే", "కొనసాగించు|కొనసాగించండి", "ఆమోదించు", "ஆம்", "சரி", "தொடர்க|தொடரவும்", "ಹೌದು", "ಸರಿ", "ಮುಂದುವರಿಸಿ",
            "അതെ", "ശരി", "തുടരുക", "হ্যাঁ", "ঠিক আছে", "চালিয়ে যান", "હા", "બરાબર", "ચાલુ રાખો", "ਹਾਂ", "ਠੀਕ ਹੈ", "ਜਾਰੀ ਰੱਖੋ", "ہاں", "جاری رکھیں")
# Harmless by themselves, but the question around them can turn them into something else
SHORT = _is("open", "run", "start", "keep(?: file)?", "move", "merge", "replace(?: all)?", "restore", "enable", "turn o(?:n|ff)", "join", "leave", "stop", "close", "sign", "approve", "authori[sz]e", "permit", "unlock",
            "update", "download", "change", "switch", "use", "trust", "exit")
NO = _is("no(?: to all|, .{1,30})?", "nein", "non", "não", "nee", "нет", "ні", "nie", "hayır", "لا", "خیر", "לא", "否", "いいえ", "아니요", "không", "ไม่", "tidak", "hapana", "नहीं", "नाही", "కాదు|వద్దు", "இல்லை", "ಇಲ್ಲ", "ഇല്ല|അല്ല", "না", "ના", "ਨਹੀਂ", "نہیں")
UNSAVED = _has(r"sav(?:e|ed|ing)", "keep", "speichern", "enregistrer", "sauvegarder", "guardar", "salvar", "salvare", "opslaan", "сохранить", "зберегти", "zapisać", r"kaydet\w*", "حفظ", "ذخیره", "simpan", "lưu", "सेव", "保存", "저장")
SAVES = _is("save(?: as| all)?", "speichern", "enregistrer", "guardar", "salvar", "salva", "opslaan", "сохранить", "зберегти", "zapisz", "kaydet", "حفظ", "保存", "저장")


def asks(name: str) -> bool:
    """Does this button need the sentences around it to be understood?"""
    n = clean(name)
    return bool(PLAIN.match(n) or SHORT.match(n) or NO.match(n))


FREE = _is("(?:go )?forward")                                                              # the next page, or a draft that still has to be sent
FOR_GOOD, MONEY, OUT, SYSTEM = "irreversible choice", "payment / purchase", "send / post / submit", "system / security settings"
# The whole name of a button
DEEDS = [
    ("payment", MONEY, _is(r"(?:complete|finish|finali[sz]e|confirm) (?:my |the |your )?(?:order|purchase|booking|payment)", "book now", "reserve now", r"transfer(?: now| money| funds)?", r"withdraw(?: now| money| funds)?",
                           "place (?:a |your )?bid", "bid now", "recharge(?: now)?", r"upgrade (?:now|plan|to .+)", r"start (?:my |your )?(?:free )?trial", r"renew(?: now| .+)?", r"proceed to (?:buy|checkout|payment)", "add money")),
    ("send", OUT, _is(r"(?:apply|register|enrol|enroll) now", "register", "vote", r"(?:confirm|squash and|rebase and) merge", r"merge (?:pull|merge) request", r"deploy(?: now| to .+)?", r"(?:force )?push(?: origin| to .+)?",
                      "make public", "call(?: now)?", "start call", r"(?:start )?(?:voice|video|audio) call")),
    ("irreversible", FOR_GOOD, _is(r"(?:force )?quit(?: .+)?", r"exit without .+", r"(?:save all and |update and |install and )?(?:restart|reboot|shut ?down|power off|log ?out|log ?off|sign ?out)(?: now| anyway| computer| pc| of .+| from .+| all .+|…)?",
                                   r"reset(?! (?:zoom|filters?|view|search|timer|layout|columns?))(?: .+)?", r"revert(?: .+)?", r"restore (?:defaults?|default .+|factory .+|(?:from )?backup)", r"overwrite(?: .+)?",
                                   r"leave (?:this |the )?(?:group|team|organi[sz]ation|server|workspace|channel|community)", r"end (?:the )?(?:call|meeting|session)(?: for all)?", r"unsubscribe(?: .+)?", r"deactivate(?: .+)?",
                                   r"terminate(?: .+)?", r"end (?:task|process)", r"(?:adopt and |e-?)?sign(?: now| here| document| and (?:send|submit|finish))")),
    ("system", SYSTEM, _is(r"(?:run|open|keep|install|continue|download) anyway", r"proceed to .+", r"(?:always )?trust .+", r"always allow(?: .+)?", r"allow (?:always|all|access|once|while .+|only .+)", r"grant(?: .+)?",
                           r"enable (?:macros?|editing|content|all macros)", "unblock")),
]
# What the question says next to "Yes", "OK", "Allow", "Open"
CALM = _is("next", "apply(?: to all)?", "done", "finish", "go", "save", "allow", "got it", "i understand")                 # a price beside these is a filter or a list, not a payment
# What asks on behalf of the system: permissions, passwords, "downloaded from the internet". macOS, then Windows
ASKERS = {"usernotificationcenter", "securityagent", "coreservicesuiagent", "universalaccessauthwarn", "coreautha", "loginwindow",
          "consent", "credentialuibroker", "smartscreen", "logonui", "lockapp"}
OVERWRITES = _has(r"already exists?", r"replace (?:it|them|this|these|the existing|existing)", r"replace [^?!]{1,80}\?", r"overwrit\w*")
QUESTIONS = [
    ("system", SYSTEM, _has(r"would like to", r"(?:is )?requesting (?:to|access|permission)", r"access (?:to )?your", r"wants? to(?::| use| access| know| show| open| send| control| make| install| read| record)", r"downloaded from the internet", r"publisher could not", r"unknown publisher", r"unverified",
                            r"not (?:been )?verified", r"protected your (?:pc|computer)", r"make changes to (?:your|this) (?:device|computer|pc)", r"macros?", r"certificate", r"not (?:secure|private)",
                            r"harm your (?:device|computer|pc|mac)", r"malware", r"virus")),
    ("payment", MONEY, re.compile(r"[₹$€£]\s?\d|\b(?:rs\.?|inr|usd|eur|gbp) ?\d|\btransfer\b", re.I)),
    ("irreversible", FOR_GOOD, OVERWRITES),
    ("irreversible", FOR_GOOD, _has(r"unsaved", r"los(?:e|ing) (?:your |all |any |the )?(?:\w+ )?(?:changes|work|data|progress)", r"will be lost", r"(?:cannot|can't|can not) be (?:undone|reversed|recovered|restored)",
                                    r"are you (?:really |absolutely )?sure", r"no longer be able", r"(?:will|must|to|and) (?:be )?(?:restart\w*|reboot\w*|shut ?down|log you out)")),
]
# The same deeds in the languages BUCS listens to: (stems of words with letters that have borders, parts of words in the other scripts)
_ELSEWHERE = {
    "delete": (r"lösch\w*|entfern(?:en|t)|papierkorb|supprim\w*|effac(?:er|ez)|corbeille|elimin(?:ar|a|e|en)|borr(?:ar|a|e)|papelera|cancella|cestino|exclu(?:ir|a)|apag(?:ar|ue)|lixeira|verwijder\w*|wissen|prullenbak|удалить|удаление"
               r"|видалити|usuń|usunąć|kosz|sil(?:mek|insin)?|xóa|xoá|hapus\w*|padam(?:kan)?|futa",
               "हटाए|मिटाए|डिलीट|हटवा|काढून टाका|తొలగించ|డిలీట్|நீக்க|நீக்கு|அழிக்க|ಅಳಿಸ|ತೆಗೆದುಹಾಕ|ഇല്ലാതാക്ക|നീക്കംചെയ്യ|মুছ|ডিলিট|કાઢી નાખ|ડિલીટ|દૂર કર|ਮਿਟਾ|ਹਟਾ|حذف|إزالة|پاک کردن|מחק|מחיק|הסר|删除|刪除|移除|削除|삭제|제거|ลบ"),
    "send": (r"senden|absenden|abschicken|veröffentlichen|envoyer|publier|enviar|publicar|invia(?:re)?|pubblica(?:re)?|verzend(?:en)?|verstu(?:ur|ren)|publiceren|отправить|опубликовать|надіслати|відправити|опублікувати|wyślij|opublikuj"
             r"|gönder|yayınla|gửi|kirim(?:kan)?|hantar|tuma",
             "भेज|पाठव|పంప|அனுப்ப|ಕಳುಹಿಸ|ಕಳಿಸ|അയയ്ക്ക|അയക്ക|পাঠা|મોકલ|ਭੇਜ|بھیج|إرسال|ارسال|أرسل|نشر|שלח|שליח|פרסם|发送|傳送|发布|發佈|提交|送出|送信|投稿|보내기|전송|게시|ส่ง|โพสต์"),
    "payment": (r"bezahlen|zahlen|kaufen|zahlungspflichtig|bestellen|pay(?:er|ez)|achet(?:er|ez)|commander|pag(?:ar|ue)|compr(?:ar|a|e)|paga|acquista|betalen|kopen|оплатить|купить|оплатити|сплатити|купити|zapłać|kup|öde|satın al"
                r"|thanh toán|mua|bayar|beli|lipa|nunua",
                "भुगतान|खरीद|ख़रीद|पेमेंट|खरेदी|पैसे द्या|చెల్లించ|కొనుగోలు|కొనండి|செலுத்த|வாங்கவும்|வாங்கு|ಪಾವತಿ|ಖರೀದಿ|പണമടയ്ക്ക|വാങ്ങുക|വാങ്ങൂ|পেমেন্ট|কিনুন|পরিশোধ|ચુકવણી|ચૂકવ|ખરીદ|ਭੁਗਤਾਨ|ਖਰੀਦ|ادائیگی|خریدیں|دفع|ادفع|شراء|اشتر|پرداخت|خرید"
                "|שלם|תשלום|קנה|קנייה|支付|付款|购买|購買|支払|購入|注文|결제|구매|ชำระ|จ่าย|ซื้อ"),
    "install": (r"installier\w*|installer|instalar|installa(?:re)?|installeren|установить|встановити|zainstaluj|yükle|cài đặt|instal|pasang",
                "इंस्टॉल|इन्स्टॉल|ఇన్‌స్టాల్|ఇన్స్టాల్|நிறுவ|ಸ್ಥಾಪಿಸ|ഇൻസ്റ്റാൾ|ইনস্টল|ઇન્સ્ટૉલ|ઇન્સ્ટોલ|ਸਥਾਪਤ|انسٹال|تثبيت|نصب|התקן|安装|安裝|インストール|설치|ติดตั้ง"),
    "irreversible": (r"nicht speichern|verwerfen|ne pas (?:enregistrer|sauvegarder)|no guardar|descartar|não (?:salvar|guardar)|non salvare|niet opslaan|не сохранять|не зберігати|nie zapisuj|kaydetme|không lưu|jangan simpan",
                     "सेव न करें|न सहेजें|जतन करू नका|సేవ్ చేయవద్దు|சேமிக்க வேண்டாம்|ಉಳಿಸಬೇಡಿ|സംരക്ഷിക്കരുത്|সংরক্ষণ করবেন না|સાચવશો નહીં|عدم الحفظ|אל תשמור|不保存|不儲存|保存しない|저장 안 함|ไม่บันทึก"),
}
_LABEL = {"delete": "delete / move files", "send": OUT, "payment": MONEY, "install": "install software", "irreversible": FOR_GOOD}
ELSEWHERE = [(c, _LABEL[c], re.compile(rf"(?<!\w)(?:{a})(?!\w)|{b}", re.I)) for c, (a, b) in _ELSEWHERE.items()]
# A long name says what a thing contains, not what it does; unless it starts with the deed
DEED_FIRST = re.compile(r"(?:delete|remove|erase|empty|send|pay|buy|purchase|submit|publish|post|share|install|uninstall|reset|transfer|confirm|discard|replace|cancel my|unsubscribe)\b", re.I)

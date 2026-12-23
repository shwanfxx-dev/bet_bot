import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import tempfile
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8718142315:AAGC6HJIohd61szN8LFzKSPH1rtz5-12iUg")

BATCH_SIZE = int(os.getenv("SRT_BATCH_SIZE", "40"))
MAX_WORKERS = int(os.getenv("SRT_WORKERS", "8"))
SEP = "\n<<<SRT_SEP>>>\n"

# فەرهەنگی جنێو و دەستەواژەکان (بەبێ سانسۆر، بەبێ «قوز» و «کێر»)
CUSTOM_GLOSSARY = {
    "son of a bitch": "کوڕی قەحپە",
    "sons of bitches": "کوڕانی قەحپە",
    "motherfucker": "بە نەفرەت بیت",
    "motherfuckers": "بە نەفرەت بن",
    "fucking": "بە نەفرەت",
    "fuck": "قووەت",
    "whore": "قەحپە",
    "slut": "سۆزانی",
    "bitch": "قەحپە",
    "bitches": "قەحپەکان",
    "bastard": "حەرامزادە",
    "bastards": "حەرامزادەکان",
    "asshole": "قوونە",
    "idiot": "گەمژە",
    "moron": "گەمژە",
    "dumbass": "کەری گەمژە",
    "shit": "پیسایی",
}

# لیستی فراوانی ناوی کەسەکان (کوڕ + کچ + هاوتا ئینگلیزییەکان) بۆ خستنە ناو “...”
PERSON_NAMES = {
    # ناوی کوڕ (کوردی و لاتین)
    "mardan", "مەردان", "shwan", "شوان", "ali", "عەلی", "ahmad", "ئەحمەد",
    "zana", "زانا", "karwan", "کاروان", "alan", "ئالان", "hemn", "هێمن",
    "rebin", "ڕێبین", "zhyar", "ژیار", "dlovan", "دڵۆڤان", "soran", "سۆران",
    "kawa", "کاوە", "aram", "ئارام", "araz", "ئاراز", "azad", "ئازاد",
    "arash", "ئارەش", "ardan", "ئەردەن", "arian", "ئاریان", "armin", "ئارمین",
    "arsalan", "ئەرسەلان", "awa", "ئاوا", "baban", "بابان", "bakhtyar", "بەختیار",
    "barham", "بەرهەم", "barzan", "بارزان", "bawar", "باوەڕ", "baz", "باز",
    "belesh", "بڵێس", "bijar", "بیژار", "bilal", "بیلال", "braw", "برەو",
    "burhan", "بورهان", "cameran", "کامەران", "choman", "چۆمان", "chwar", "چوار",
    "dara", "دارا", "dario", "داریۆ", "dastan", "دەستان", "dawan", "داوان",
    "diako", "دیاکۆ", "diar", "دیار", "dilshad", "دڵشاد", "dler", "دلێر",
    "drin", "درین", "ebrahim", "ئیبراهیم", "erbil", "هەولێر", "farhad", "فەرهاد",
    "farman", "فەرمان", "fatah", "فەتاح", "goran", "گۆران", "garmian", "گەرمیان",
    "hadi", "هادی", "hakar", "هاکار", "halo", "هەڵۆ", "hamid", "حەمید",
    "harlem", "هەرێم", "hashim", "هاشم", "hawkar", "هاوکار", "hawraz", "هەورامان",
    "haval", "هاوڵ", "hazhar", "هەژار", "hewa", "هیوا", "hiwa", "هیوا",
    "hoshmand", "هۆشمەند", "hunar", "هونەر", "hussein", "حوسێن", "idris", "ئیدریس",
    "jar", "ژار", "kamal", "کەمال", "kardo", "کاردۆ", "karim", "کەریم",
    "karzan", "کارزان", "kashan", "کەشان", "kazhal", "کەژاڵ", "khaled", "خالید",
    "khasraw", "خەسرەو", "khezr", "خزر", "kochar", "کۆچەر", "koord", "کورد",
    "kosar", "کۆسار", "kwestan", "کوێستان", "lawand", "لەڤەند", "lewan", "لێوان",
    "loghman", "لوقمان", "mahmood", "مەحموود", "majid", "مەجید", "masoud", "مەسعود",
    "masrour", "مەسرور", "mazhar", "مەزهەر", "mehran", "مێهران", "meran", "مێران",
    "milad", "میلاد", "mir", "میر", "mohammad", "محەمەد", "mohsin", "موحسین",
    "mukhtar", "موختار", "mustafa", "مستەفا", "nabaz", "نەبەز", "nadir", "نادر",
    "nahro", "نەهرۆ", "najm", "نەجم", "namo", "نامۆ", "nariman", "نەریمان",
    "navid", "نەڤید", "nawzad", "نەوزاد", "nechirvan", "نێچیرڤان", "niyaz", "نیاز",
    "omar", "عومەر", "osman", "عوسمان", "pasha", "پاشا", "peshraw", "پێشڕەو",
    "pshtiwan", "پشتیوان", "qadir", "قادر", "rabin", "ڕابین", "rafe", "ڕەفعەت",
    "ragaz", "ڕەگەز", "ramazan", "ڕەمەزان", "rand", "ڕەند", "rasoul", "ڕەسوڵ",
    "rawand", "ڕەواند", "raz", "ڕاز", "rezgar", "ڕزگار", "ribar", "ڕێبەر",
    "rizgar", "ڕزگار", "rozh", "ڕۆژ", "rozhgar", "ڕۆژگار", "salar", "سالار",
    "saman", "سامان", "sami", "سامی", "sardar", "سەردار", "sarkawt", "سەرکەوت",
    "sarmad", "سەرمەد", "saro", "سارۆ", "sawar", "سوار", "shaho", "شاهۆ",
    "shamal", "شەماڵ", "sharo", "شارۆ", "shaswar", "شاسوار", "shawan", "شەوان",
    "sherko", "شێرکۆ", "sherwan", "شێروان", "shihab", "شیهاب", "shorsh", "شۆڕش",
    "sirwan", "سیروان", "sobhi", "سوبحی", "sohrab", "سوهراب", "tareq", "تاریق",
    "tawfik", "تۆفیق", "twana", "توانا", "warya", "وریا", "wasim", "وەسیم",
    "yasin", "یاسین", "yousif", "یووسف", "zanyar", "زانیار", "zarar", "زەرەر",
    "zardasht", "زەردەشت", "zari", "زەری", "zheer", "ژیر", "zinar", "زینار",
    "zirak", "زیرەک", "zober", "زوبێر", "zozan", "زۆزان",

    # ناوی کچ (کوردی و لاتین)
    "sara", "سارا", "nazanin", "نازەنین", "lava", "لاڤە", "avesta", "ئاڤێستا",
    "alan", "ئالان", "anya", "ئانیا", "ara", "ئارا", "araz", "ئاراز",
    "arezu", "ئارەزوو", "arjin", "ئەرژین", "armina", "ئەرمینا", "arwan", "ئەروان",
    "arya", "ئاریا", "ashna", "ئاشنا", "ashty", "ئاشتی", "ava", "ئاڤا",
    "avan", "ئاڤان", "avraz", "ئاڤراز", "awal", "ئاواڵ", "awara", "ئاوارە",
    "awaz", "ئاواز", "aysha", "عایشە", "azhin", "ئاژین", "bahar", "بەهار",
    "banaz", "بانەز", "banu", "بانوو", "baran", "باران", "barin", "بارین",
    "bawan", "باوان", "bayar", "بەیار", "bayan", "بەیان", "bazyan", "بازیان",
    "bean", "بیان", "belesh", "بڵێسە", "benaz", "بێناز", "berivan", "بەریڤان",
    "berna", "بێرنا", "besh", "بەش", "bina", "بینا", "bira", "بیرا",
    "blnd", "بڵند", "bozan", "بۆزان", "bra", "برا", "brusk", "بروسک",
    "chala", "چاڵا", "chaman", "چەمەن", "chawan", "چاوان", "chinar", "چنار",
    "chira", "چرا", "choman", "چۆمان", "chra", "چرا", "chrahan", "چراهان",
    "dalia", "دالیا", "danial", "دانیال", "darya", "دەریا", "dastan", "دەستان",
    "dawan", "داوان", "delal", "دەلال", "dena", "دێنا", "dilan", "دیلان",
    "dilber", "دڵبەر", "dilnaz", "دڵناز", "dilsah", "دڵسۆز", "dina", "دینا",
    "dlan", "دڵان", "dlbin", "دڵبین", "dlnya", "دڵنیا", "dlpak", "دڵپاک",
    "dlshen", "دڵشێن", "doz", "دۆز", "drin", "درین", "dunya", "دنیا",
    "elan", "ئیلان", "elena", "ئێلێنا", "elin", "ئێلین", "emina", "ئەمینە",
    "evan", "ئێڤان", "evin", "ئێڤین", "evindar", "ئێڤیندار", "fatima", "فاتیمە",
    "fidan", "فیدان", "fira", "فیرا", "galawizh", "گەلاوێژ", "gashbin", "گەشبین",
    "gawhar", "گەوهەر", "gazal", "غەزال", "geyla", "گەیلا", "gezh", "گێژ",
    "gilas", "گیلاس", "gin", "گین", "gol", "گوڵ", "golala", "گوڵاڵە",
    "golbahar", "گوڵبەهار", "golchin", "گوڵچین", "golistan", "گوڵستان", "golnaz", "گوڵناز",
    "golshan", "گوڵشەن", "gona", "گۆنا", "gula", "گولا", "gulale", "گوڵاڵە",
    "halala", "هەڵاڵە", "hale", "هەڵە", "hana", "هانا", "hanar", "هەنار",
    "hanara", "هەنارا", "hawar", "هاوار", "hawraz", "هەورامان", "haya", "هەیا",
    "hedi", "هێدی", "helale", "هیلالە", "helin", "هێلین", "helisa", "هێلیسا",
    "hemin", "هێمن", "heva", "هێڤا", "hevin", "هێڤین", "hewa", "هیوا",
    "hilan", "هیلان", "hina", "هێنا", "hinar", "هێنار", "hira", "هیرا",
    "hiva", "هیوا", "huda", "هودا", "hunar", "هونەر", "ilan", "ئیلان",
    "ilham", "ئیلهام", "ina", "ئینا", "inaya", "ئینایا", "ira", "ئیرا",
    "isra", "ئیسرا", "jehan", "جیهان", "jian", "ژیان", "jila", "ژیلا",
    "jina", "ژینا", "jino", "ژینۆ", "jwan", "جوان", "jwana", "جوانا",
    "kajal", "کاژاڵ", "kalia", "کالیا", "kanya", "کانیا", "kanyaw", "کانیەو",
    "kardo", "کاردۆ", "kashan", "کەشان", "kawa", "کاوە", "kazhal", "کەژاڵ",
    "kezha", "کێژا", "kezhan", "کێژان", "khalat", "خەڵات", "khanza", "خانزاد",
    "khanzad", "خانزاد", "khatun", "خاتوون", "khawla", "خەولە", "khazel", "خەزەل",
    "khezal", "خەزاڵ", "khorshid", "خۆرشی", "kiana", "کیانا", "kilan", "کیلان",
    "kizhan", "کیژان", "kochar", "کۆچەر", "koka", "کۆکا", "kosar", "کۆسار",
    "kwestan", "کوێستان", "laila", "لەیلا", "lala", "لالە", "lana", "لانا",
    "lanja", "لەنجە", "lara", "لارا", "lava", "لاڤە", "lavin", "لاڤین",
    "leila", "لەیلا", "lena", "لێنا", "lewan", "لێوان", "lia", "لیا",
    "lily", "لیلی", "lina", "لینا", "liza", "لیزا", "luna", "لونا",
    "mahabad", "مەهاباد", "mahsa", "مەهسا", "mana", "مانا", "mandana", "ماندانا",
    "mang", "مانگ", "maniya", "مانیا", "mara", "مارا", "maral", "ماراڵ",
    "maryam", "مەریەم", "may", "مەی", "maya", "مایا", "mazin", "مازین",
    "medya", "میدیا", "meena", "مینا", "mega", "مێگا", "mehr", "مێهر",
    "mehra", "مێهرا", "mehri", "مێهری", "mena", "مێنا", "meran", "مێران",
    "merna", "مێرنا", "mery", "مێری", "mila", "میلا", "milena", "میلێنا",
    "mina", "مینا", "mirna", "میرنا", "misha", "میشا", "mistr", "میستر",
    "mona", "مۆنا", "nadi", "نادی", "nadia", "نادیە", "nafas", "نەفەس",
    "nagin", "نگین", "nahid", "ناهید", "nala", "ناڵە", "nama", "نامە",
    "nana", "نانا", "nara", "نارا", "narges", "نێرگز", "narin", "نارین",
    "narmilan", "نەرمیلان", "nary", "ناری", "nasrin", "نەسرین", "nawa", "نەوا",
    "nazanin", "نازەنین", "nazdar", "نازدار", "nazik", "نازیک", "negar", "نیگار",
    "negin", "نگین", "nema", "نێما", "nena", "نێنا", "nergiz", "نێرگز",
    "nesrin", "نەسرین", "nida", "نیدا", "nigar", "نیگار", "nila", "نیلا",
    "nina", "نینا", "nisa", "نیسا", "niyan", "نیان", "noor", "نوور",
    "nora", "نۆرا", "noshin", "نۆشین", "noura", "نوورە", "noya", "نۆیا",
    "nroz", "نەورۆز", "nsha", "نشا", "nwar", "نوار", "nwe", "نوێ",
    "nzhda", "نەژدە", "pakshan", "پەخشان", "parisa", "پەریسا", "parwa", "پەروا",
    "parwan", "پەروان", "parwin", "پەروین", "payam", "پەیام", "payman", "پەیمان",
    "pazhar", "پەژار", "penus", "پێنووس", "pera", "پێرا", "peri", "پەری",
    "perish", "پەرێش", "perla", "پێرلا", "perwan", "پەروان", "petal", "پێتاڵ",
    "pila", "پیلا", "pira", "پیرا", "piruz", "پیروز", "pishang", "پێشەنگ",
    "pishko", "پێشکۆ", "plan", "پلان", "pooya", "پویا", "prsha", "پرشا",
    "pzhwar", "پژوار", "rabea", "ڕابیعە", "rabia", "ڕابیە", "raha", "ڕەها",
    "rahila", "ڕەحیلە", "rain", "ڕەین", "rama", "ڕاما", "ramin", "ڕامین",
    "rana", "ڕانا", "randa", "ڕەندا", "rani", "ڕانی", "ranya", "ڕانیە",
    "rasa", "ڕاسا", "rashe", "ڕەشە", "ravin", "ڕاڤین", "rawa", "ڕاوا",
    "rawaz", "ڕەواز", "raz", "ڕاز", "raza", "ڕەزا", "razan", "ڕەزان",
    "rebar", "ڕێبەر", "rebin", "ڕێبین", "regaz", "ڕێگاز", "reka", "ڕێگا",
    "rema", "ڕێما", "rena", "ڕێنا", "renas", "ڕێناس", "rera", "ڕێرا",
    "resha", "ڕێشا", "reva", "ڕێڤا", "rewa", "ڕێوا", "rezan", "ڕێزان",
    "rima", "ڕیما", "rina", "ڕینا", "risha", "ڕیشا", "rita", "ڕیتا",
    "riva", "ڕیڤا", "roja", "ڕۆژا", "rojin", "ڕۆژین", "rokan", "ڕۆکان",
    "rokhsar", "ڕوخسار", "roma", "ڕۆما", "ronak", "ڕووناک", "rona", "ڕۆنا",
    "roshna", "ڕۆشنا", "roza", "ڕۆزا", "rozh", "ڕۆژ", "rozhan", "ڕۆژان",
    "rozhda", "ڕۆژدە", "rozhin", "ڕۆژین", "rubar", "ڕووبار", "ruksar", "ڕووخسار",
    "runak", "ڕووناک", "ruya", "ڕوئیا", "saba", "سەبا", "sabah", "سەباح",
    "sada", "سەدا", "sadia", "سادیە", "safa", "سەفا", "sahand", "سەهەند",
    "sahar", "سەحەر", "sahin", "شاهین", "sajida", "ساجیدە", "salma", "سەلما",
    "sama", "سەما", "samar", "سەمەر", "samira", "سەمیرە", "sana", "سەنا",
    "sanar", "سەنار", "sanaria", "سەناریا", "sara", "سارا", "sarah", "سارە",
    "saran", "ساران", "sarbast", "سەربەست", "sari", "ساری", "sarin", "سارین",
    "sarmad", "سەرمەد", "saro", "سارۆ", "sarya", "ساریا", "sasan", "ساسان",
    "sata", "سەتا", "savin", "ساڤین", "sawa", "ساوا", "sazan", "سازان",
    "seba", "سێبا", "sebar", "سێبەر", "sedra", "سێدرا", "seema", "سیما",
    "selin", "سێلین", "sema", "سیما", "sena", "سێنا", "serwa", "سێروا",
    "seva", "سێڤا", "sevan", "سێڤان", "sevin", "سێڤین", "shabnam", "شەونم",
    "shad", "شاد", "shadi", "شادی", "shadman", "شادمان", "shafa", "شەفا",
    "shaha", "شەها", "shahnaz", "شەهناز", "shahram", "شەهرام", "shahriar", "شەهریار",
    "shaima", "شەیما", "shakiba", "شەکیبا", "shalaw", "شەڵاو", "shama", "شەما",
    "shaman", "شەمان", "shana", "شانا", "shani", "شانی", "shano", "شانۆ",
    "shara", "شارا", "sharan", "شاران", "shari", "شاری", "sharin", "شارین",
    "sharm", "شەرم", "sharo", "شارۆ", "shaswar", "شاسوار", "shawn", "شاون",
    "shayda", "شەیدا", "shazad", "شازاد", "sheila", "شێلا", "shen", "شێن",
    "shena", "شێنا", "sheno", "شێنۆ", "sheraz", "شێراز", "sherin", "شێرین",
    "sheva", "شێڤا", "shevan", "شێڤان", "shevin", "شێڤین", "shila", "شیلا",
    "shilan", "شیلان", "shina", "شینا", "shinay", "شینەی", "shirin", "شیرین",
    "shivan", "شیڤان", "shiya", "شیا", "shler", "شلێر", "shna", "شنا",
    "shno", "شنۆ", "shokh", "شۆخ", "shokhan", "شۆخان", "shora", "شۆرا",
    "shoresh", "شۆڕش", "shoxan", "شۆخان", "shukria", "شوکریە", "shwan", "شوان",
    "sima", "سیما", "simin", "سیمین", "sina", "سینا", "sira", "سیرا",
    "siran", "سیران", "sita", "سیتا", "sivan", "سیڤان", "siyar", "سیار",
    "slava", "سلاڤا", "sniper", "سنایپەر", "sofi", "سۆفی", "soha", "سۆها",
    "sohayla", "سوهەیلا", "sohel", "سوهەیل", "solin", "سۆلین", "soma", "سۆما",
    "somaya", "سومەیە", "sona", "سۆنا", "sonia", "سۆنیا", "soran", "سۆران",
    "sorena", "سۆرێنا", "sosan", "سۆسان", "soud", "سوود", "soz", "سۆز",
    "sozan", "سۆزان", "sozi", "سۆزی", "sula", "سولا", "sumaya", "سومەیە",
    "sun", "سەن", "sura", "سورا", "susan", "سووسان", "svan", "سڤان",
    "tala", "تاڵا", "talar", "تەلار", "tana", "تانا", "tanya", "تانیا",
    "tara", "تارا", "tarana", "تەرانە", "tavan", "تاڤان", "tavin", "تاڤین",
    "tawar", "تاوەر", "taya", "تایا", "teba", "تێبا", "teko", "تێکۆ",
    "telar", "تەلار", "tera", "تێرا", "terin", "تێرین", "tina", "تینا",
    "tishk", "تیشک", "tola", "تۆلا", "toma", "تۆما", "tova", "تۆڤا",
    "tovan", "تۆڤان", "trifa", "تریفا", "tuba", "توبا", "turan", "توران",
    "tusha", "توشا", "twana", "توانا", "uda", "ئودا", "ulya", "ئولیا",
    "uma", "ئوما", "umida", "ئومیدا", "una", "ئونا", "ura", "ئورا",
    "urfa", "ئورفا", "usha", "ئوشا", "valla", "ڤەڵا", "vana", "ڤانا",
    "vanessa", "ڤانێسا", "varin", "ڤارین", "vava", "ڤاڤا", "veda", "ڤێدا",
    "vega", "ڤێگا", "vela", "ڤێلا", "vena", "ڤێنا", "vera", "ڤێرا",
    "verda", "ڤێردا", "vesa", "ڤێسا", "vida", "ڤیدا", "vian", "ڤیان",
    "vina", "ڤینا", "vinus", "ڤینۆس", "viola", "ڤیۆلا", "vira", "ڤیرا",
    "vita", "ڤیتا", "viva", "ڤیڤا", "vyan", "ڤیان", "wala", "وەڵا",
    "wan", "وان", "wana", "وانا", "wara", "وارا", "waran", "واران",
    "warin", "وارین", "warya", "وریا", "wasta", "وەستا", "wata", "واتا",
    "wazan", "وەزان", "wela", "وێڵا", "wena", "وێنە", "wera", "وێرا",
    "wesa", "وێسا", "wida", "ویدا", "wina", "وینا", "wira", "ویرا",
    "wisha", "وشە", "wita", "ویتا", "wiva", "ڤیڤا", "wlad", "وڵات",
    "xana", "خانە", "xani", "خانی", "xazal", "خەزاڵ", "xazel", "خەزەل",
    "xela", "خێڵا", "xena", "خێنا", "xera", "خێرا", "xew", "خەو",
    "xina", "خێنا", "xira", "خیرا", "xosha", "خۆشا", "xoshav", "خۆشەڤ",
    "xoshnaw", "خۆشناو", "xoy", "خۆی", "xula", "خولا", "xuna", "خونا",
    "yada", "یادە", "yadi", "یادی", "yara", "یارا", "yaran", "یاران",
    "yarin", "یارین", "yasha", "یاشا", "yasmin", "یاسەمین", "yava", "یاڤا",
    "yavar", "یاڤەر", "yavin", "یاڤین", "yaza", "یازە", "yeda", "یێدا",
    "yega", "یێگا", "yela", "یێلا", "yena", "یێنا", "yera", "یێرا",
    "yeta", "یێتا", "yida", "ییدا", "yina", "یینا", "yira", "ییرا",
    "ylda", "یەڵدا", "yola", "یۆلا", "yona", "یۆنا", "yora", "یۆرا",
    "yosa", "یۆسا", "yova", "یۆڤا", "yuda", "یودا", "yula", "یولا",
    "yuna", "یونا", "yura", "یورا", "yusa", "یوسا", "yuva", "یوڤا",
    "zada", "زادە", "zadi", "زادی", "zaha", "زەها", "zahra", "زەهرا",
    "zala", "زاڵا", "zalan", "زاڵان", "zaman", "زەمان", "zana", "زانا",
    "zanda", "زەندە", "zani", "زانی", "zara", "زارا", "zaran", "زاران",
    "zarin", "زەڕین", "zarya", "زاریا", "zava", "زاڤا", "zavar", "زاڤەر",
    "zavin", "زاڤین", "zaya", "زایا", "zayn", "زەین", "zaynab", "زەینەب",
    "zeda", "زێدا", "zega", "زێگا", "zela", "زێلا", "zena", "زێنا",
    "zera", "زێرا", "zerin", "زێڕین", "zeta", "زێتا", "zhal", "ژاڵ",
    "zhala", "ژاڵە", "zhalan", "ژاڵان", "zhan", "ژان", "zhana", "ژانا",
    "zhar", "ژار", "zhara", "ژارا", "zharin", "ژارین", "zhawa", "ژاوا",
    "zhawan", "ژاوان", "zhawin", "ژاوین", "zhaya", "ژایا", "zheda", "ژێدا",
    "zhega", "ژێگا", "zhela", "ژێلا", "zhena", "ژێنا", "zhera", "ژێرا",
    "zheta", "ژێتا", "zhida", "ژیدا", "zhila", "ژیلا", "zhiman", "ژیمان",
    "zhin", "ژین", "zhina", "ژینا", "zhinan", "ژینان", "zhindar", "ژیندار",
    "zhino", "ژینۆ", "zhira", "ژیرا", "zhir", "ژیر", "zhist", "ژیست",
    "zhita", "ژیتا", "zhiva", "ژیڤا", "zhivan", "ژیڤان", "zhoan", "ژۆان",
    "zhola", "ژۆڵا", "zhona", "ژۆنا", "zhora", "ژۆرا", "zhosa", "ژۆسا",
    "zhova", "ژۆڤا", "zhuda", "ژودا", "zhula", "ژولا", "zhuna", "ژونا",
    "zhura", "ژورا", "zhusa", "ژوسا", "zhuva", "ژوڤا", "zhyar", "ژیار",
    "zhyara", "ژیارا", "zhyarin", "ژیارین", "zida", "زیدا", "ziga", "زیگا",
    "zila", "زیلا", "zina", "زینا", "zinar", "زینار", "zinin", "زینین",
    "zira", "زیرا", "zirak", "زیرەک", "zita", "زیتا", "ziva", "زیڤا",
    "zivan", "زیڤان", "ziva", "زیڤا", "zoda", "زۆدا", "zola", "زۆڵا",
    "zona", "زۆنا", "zora", "زۆرا", "zosa", "زۆسا", "zova", "زۆڤا",
    "zozan", "زۆزان", "zuda", "زودا", "zula", "زولا", "zuna", "زونا",
    "zura", "زورا", "zusa", "زوسا", "zuva", "زوڤا",
}

# وشە کوردییەکان کە نابێت وەک ناوی کەس لەناو “...” دابنرێن
NON_NAME_WORDS = {
    "من", "تۆ", "ئەو", "ئێمە", "ئێوە", "ئەوان", "لە", "بە", "بۆ", "لەسەر", "لەناو",
    "بەهۆی", "دەبێت", "نابێت", "بوو", "بێت", "کە", "و", "یا", "یان", "ئەم", "ئەوەی",
    "گەڕەکەم", "گەڕەک", "ماڵ", "ماڵمان", "قەحپە", "نەفرەت", "قووەت", "پیسایی", "گەمژە",
    "برا", "ژین", "ژیان", "باران", "بەهار", "هیوا", "گۆڵ", "گوڵ", "ڕۆژ", "مانگ", "شەو",
    "شار", "کورد", "وان", "ناو", "دۆز", "بەش", "خەو", "خۆی", "دڵ", "چاو",
}

FORBIDDEN_PUNCT_PATTERN = re.compile(r"[.,!:;،؛؟?…]+")
_CACHE_LOCK = threading.Lock()
_TRANSLATION_CACHE: dict[str, str] = {}


@dataclass
class SubtitleBlock:
    index: int
    timing: str
    content: str


def parse_srt(text: str) -> list[SubtitleBlock]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    raw_blocks = re.split(r"\n\s*\n+", text)
    blocks: list[SubtitleBlock] = []

    for i, raw in enumerate(raw_blocks, start=1):
        lines = [line.rstrip() for line in raw.split("\n") if line.strip() != ""]
        if len(lines) < 2:
            continue

        timing_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
        if timing_idx == -1:
            continue

        timing = lines[timing_idx].strip()
        content = "\n".join(lines[timing_idx + 1 :]).strip()

        idx = i
        if timing_idx == 1:
            try:
                idx = int(lines[0].strip())
            except ValueError:
                idx = i

        blocks.append(SubtitleBlock(index=idx, timing=timing, content=content))

    return blocks


def compose_srt(blocks: list[SubtitleBlock]) -> str:
    out = []
    for i, b in enumerate(blocks, start=1):
        out.append(f"{i}\n{b.timing}\n{b.content}")
    return "\n\n".join(out) + ("\n" if out else "")


def apply_glossary(text: str) -> str:
    result = text
    for eng_word in sorted(CUSTOM_GLOSSARY.keys(), key=len, reverse=True):
        ku_word = CUSTOM_GLOSSARY[eng_word]
        result = re.sub(rf"\b{re.escape(eng_word)}\b", ku_word, result, flags=re.IGNORECASE)
    return result


def wrap_person_names(text: str) -> str:
    result = text

    if PERSON_NAMES:
        names_sorted = sorted(PERSON_NAMES, key=len, reverse=True)
        names_pattern = "|".join(re.escape(n) for n in names_sorted)
        pattern = re.compile(rf'(?<!“)(?<!")(?<!\w)({names_pattern})(?!\w)(?!")(?!”)', re.IGNORECASE)
        result = pattern.sub(lambda m: f"“{m.group(1)}”", result)

    def wrap_eng_name(match: re.Match) -> str:
        word = match.group(1)
        if word.lower() in {n.lower() for n in PERSON_NAMES}:
            return f"“{word}”"
        return word

    result = re.sub(
        r'(?<!“)(?<!")\b([A-Z][a-z]{2,})\b(?!")(?!”)',
        wrap_eng_name,
        result,
    )

    for word in NON_NAME_WORDS:
        result = re.sub(rf"“{re.escape(word)}”", word, result)

    return result


def normalize_sorani_text(text: str) -> str:
    """چاککردنی ڕێنووس و دەستەواژەی کوردی سۆرانی"""
    t = text.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")

    replacements = [
        (r"\bلە\s+گەرەکم\b", "لە گەڕەکەم"),
        (r"\bلە\s+گەڕەکم\b", "لە گەڕەکەم"),
        (r"\bگەرەکم\b", "گەڕەکەم"),
        (r"\bگەرەک\b", "گەڕەک"),
        (r"\bمەرەکم\b", "مەڕەکەم"),
        (r"\bئەوەی کە\b", "کە"),
        (r"\bمن دەبێت\b", "دەبێت"),
        (r"\bتۆ دەبێت\b", "دەبێت"),
        (r"\bبۆ چی\b", "بۆچی"),
        (r"\bلە سەر\b", "لەسەر"),
        (r"\bلە ناو\b", "لەناو"),
        (r"\bبە هۆی\b", "بەهۆی"),
        (r"\bئەمە چییە\b", "ئەمە چییە"),
        (r"\bمن نامەوێت\b", "نامەوێت"),
        (r"\bتۆ نازانیت\b", "نازانیت"),
    ]
    for pat, rep in replacements:
        t = re.sub(pat, rep, t)

    t = re.sub(r"\b([ئ-ی]+)(ر)م\b", r"\1ڕم", t)
    return t


def polish_sorani_text(text: str) -> str:
    with_glossary = apply_glossary(text)
    cleaned = FORBIDDEN_PUNCT_PATTERN.sub(" ", with_glossary)
    cleaned = cleaned.replace('"', "").replace("'", "")
    cleaned = normalize_sorani_text(cleaned)
    cleaned = wrap_person_names(cleaned)
    cleaned = apply_glossary(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def translate_google_batch(lines: list[str], source_lang: str = "auto", target_lang: str = "ckb") -> list[str] | None:
    joined = SEP.join(lines)
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source_lang,
        "tl": target_lang,
        "dt": "t",
        "q": joined,
    })
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated_joined = "".join(part[0] for part in data[0] if part and part[0]).strip()
                parts = re.split(r"\s*<<<\s*SRT_SEP\s*>>>\s*", translated_joined, flags=re.IGNORECASE)
                if len(parts) == len(lines):
                    return [p.strip() for p in parts]
    except Exception:
        return None
    return None


def translate_mymemory_line(line: str, target_lang: str = "ckb-IQ") -> str:
    params = urllib.parse.urlencode({
        "q": line,
        "langpair": f"en|{target_lang}",
    })
    url = f"https://api.mymemory.translated.net/get?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = (data.get("responseData") or {}).get("translatedText")
            if translated:
                return translated.strip()
    except Exception:
        pass
    return line


def translate_batch_worker(batch_items: list[tuple[int, str]]) -> list[tuple[int, str]]:
    results: list[tuple[int, str]] = []
    to_translate_indices: list[int] = []
    to_translate_lines: list[str] = []

    for orig_idx, raw_content in batch_items:
        clean_line = " ".join(raw_content.splitlines()).strip()
        if not clean_line:
            results.append((orig_idx, ""))
            continue

        if re.search(r"[\u0600-\u06FF]", clean_line):
            results.append((orig_idx, polish_sorani_text(clean_line)))
            continue

        with _CACHE_LOCK:
            cached = _TRANSLATION_CACHE.get(clean_line)

        if cached is not None:
            results.append((orig_idx, cached))
        else:
            to_translate_indices.append(orig_idx)
            to_translate_lines.append(clean_line)

    if to_translate_lines:
        batch_translated = translate_google_batch(to_translate_lines)
        if batch_translated is None:
            mid = len(to_translate_lines) // 2
            if mid > 0:
                left = translate_google_batch(to_translate_lines[:mid])
                right = translate_google_batch(to_translate_lines[mid:])
                if left is not None and right is not None:
                    batch_translated = left + right

        if batch_translated is None:
            batch_translated = [translate_mymemory_line(line) for line in to_translate_lines]

        for orig_idx, src_line, trans_line in zip(to_translate_indices, to_translate_lines, batch_translated):
            polished = polish_sorani_text(trans_line)
            with _CACHE_LOCK:
                _TRANSLATION_CACHE[src_line] = polished
            results.append((orig_idx, polished))

    return results


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Please send an .srt file to translate the sentences into Kurdish."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc or not (doc.file_name or "").lower().endswith(".srt"):
        await update.message.reply_text("Please send a valid .srt file.")
        return

    status_msg = await update.message.reply_text("Translating your .srt file (fast mode)...")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = os.path.join(tmp_dir, doc.file_name)
            output_path = os.path.join(tmp_dir, f"sorani_{doc.file_name}")

            tg_file = await doc.get_file()
            await tg_file.download_to_drive(input_path)

            with open(input_path, "r", encoding="utf-8-sig", errors="replace") as f:
                subtitles = parse_srt(f.read())

            if not subtitles:
                await status_msg.edit_text("Could not read any subtitle blocks from this .srt file.")
                return

            total = len(subtitles)
            indexed_items = [(i, sub.content) for i, sub in enumerate(subtitles)]
            batches = [indexed_items[i : i + BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]

            loop = asyncio.get_running_loop()
            completed = 0
            last_pct = -1

            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                futures = [loop.run_in_executor(executor, translate_batch_worker, b) for b in batches]
                for fut in asyncio.as_completed(futures):
                    batch_res = await fut
                    for idx, ku_text in batch_res:
                        subtitles[idx].content = ku_text
                    completed += len(batch_res)
                    pct = int((completed / total) * 100)
                    if pct >= last_pct + 15 or completed == total:
                        last_pct = pct
                        try:
                            await status_msg.edit_text(
                                f"Translating... {pct}% ({completed}/{total} lines)"
                            )
                        except Exception:
                            pass

            srt_output = compose_srt(subtitles)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(srt_output)

            with open(output_path, "rb") as f:
                await update.message.reply_document(
                    document=f,
                    filename=f"sorani_{doc.file_name}",
                    caption=f"Done! Translated {total} lines into Sorani Kurdish.",
                )

        try:
            await status_msg.delete()
        except Exception:
            pass

    except Exception as e:
        await status_msg.edit_text(f"Translation failed: {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"Telegram error: {context.error}")


def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_error_handler(error_handler)
    print("Bot is running (fast SRT translation mode)...")
    app.run_polling()


if __name__ == "__main__":
    main()

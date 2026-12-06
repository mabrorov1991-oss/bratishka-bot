import logging
import random
import re

logger = logging.getLogger(__name__)

# Kategoriyalar
CATS = {
    "retro": "Retro",
    "sim": "Simulyator",
    "sport": "Sport",
    "puzzle": "Puzzle",
    "quiz": "Quiz",
    "cards": "Cards",
}

# game_key -> (title, category)
GAMES = {
    "tictactoe": ("Tic-Tac-Toe", "retro"),
    "rps": ("Tosh-Qaychi-Qog'oz", "retro"),
    "slot": ("Slot Machine", "retro"),
    "guess": ("Sonni top", "retro"),
    "nim": ("Nim (chiroqlar)", "retro"),
    "tycoon": ("Tycoon", "sim"),
    "farm": ("Ferma", "sim"),
    "pet": ("Uy hayvoni", "sim"),
    "racing": ("Poyga", "sport"),
    "boxing": ("Boks", "sport"),
    "penalty": ("Penalty", "sport"),
    "basketball": ("Basketbol", "sport"),
    "memory": ("Memory", "puzzle"),
    "scramble": ("So'z yig'ish", "puzzle"),
    "riddle": ("Topishmoq", "puzzle"),
    "trivia": ("Trivia", "quiz"),
    "math": ("Matematika", "quiz"),
    "emoji": ("Emoji top", "quiz"),
    "flag": ("Bayroq", "quiz"),
    "capital": ("Poytaxt", "quiz"),
    "blackjack": ("Blackjack", "cards"),
    "higherlower": ("Yuqori/Past", "cards"),
}

S = {}  # o'yin holati: (chat_id, message_id) -> dict


def _key(q):
    return (q.message.chat_id, q.message.message_id)


async def _edit(q, text, kb):
    try:
        await q.edit_message_text(text, reply_markup=kb)
    except Exception as e:
        logger.error("O'yin yangilash xatosi: %s", e)


def _rows(buttons, per=2):
    return [buttons[i:i + per] for i in range(0, len(buttons), per)]


async def game_menu(update, context):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    kb = [[InlineKeyboardButton(name, callback_data=f"g:cat:{cid}")] for cid, name in CATS.items()]
    await update.message.reply_text("O'yinlar! Kategoriyani tanlang:", reply_markup=InlineKeyboardMarkup(kb))


async def _cat_cb(q, cid):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    btns = [InlineKeyboardButton(title, callback_data=f"g:play:{gk}") for gk, (title, cat) in GAMES.items() if cat == cid]
    kb = _rows(btns, 2) + [[InlineKeyboardButton("Orqaga", callback_data="g:menu:")]]
    await _edit(q, f"{CATS[cid]} o'yinlari:", InlineKeyboardMarkup(kb))


async def start_game(q, gk):
    if gk not in GAMES:
        return
    _key(q)
    S[_key(q)] = {"game": gk}
    fn = {
        "tictactoe": _g_ttt, "rps": _g_rps, "slot": _g_slot, "guess": _g_guess, "nim": _g_nim,
        "tycoon": _g_tycoon, "farm": _g_farm, "pet": _g_pet,
        "racing": _g_racing, "boxing": _g_boxing, "penalty": _g_penalty, "basketball": _g_basket,
        "memory": _g_memory, "scramble": _g_scramble, "riddle": _g_riddle,
        "trivia": _g_quiz, "math": _g_quiz, "emoji": _g_quiz, "flag": _g_quiz, "capital": _g_quiz,
        "blackjack": _g_blackjack, "higherlower": _g_higherlower,
    }[gk]
    await fn(q)


# ---------- Retro ----------
async def _g_ttt(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.update(board=[""] * 9, over=False)
    await _render_ttt(q)


async def _render_ttt(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    b = st["board"]
    btns = [InlineKeyboardButton(b[i] or " ", callback_data=f"g:tictactoe:move:{i}") for i in range(9)]
    kb = _rows(btns, 3) + [[InlineKeyboardButton("Qayta", callback_data="g:play:tictactoe")]]
    await _edit(q, "Tic-Tac-Toe (sen X, bot O):\n" + _ttt_grid(b), InlineKeyboardMarkup(kb))


def _ttt_grid(b):
    return "\n".join(" ".join(x or "." for x in b[i:i + 3]) for i in (0, 3, 6))


def _ttt_winner(b):
    for a, c, d in ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)):
        if b[a] and b[a] == b[c] == b[d]:
            return b[a]
    return None


async def _ttt_move(q, i):
    st = S[_key(q)]
    b = st["board"]
    if st["over"] or b[i]:
        return
    b[i] = "X"
    w = _ttt_winner(b)
    if w:
        st["over"] = True
        await _render_ttt(q)
        await _edit(q, ("Yutding!" if w == "X" else "Bot yutdi!") + "\n" + _ttt_grid(b), _ttt_kb())
        return
    if all(b):
        st["over"] = True
        await _edit(q, "Durang!\n" + _ttt_grid(b), _ttt_kb())
        return
    # bot
    empty = [i for i, x in enumerate(b) if not x]
    # bloklash/yutish
    for x in empty:
        b[x] = "O"
        if _ttt_winner(b) == "O":
            break
        b[x] = ""
    else:
        b[random.choice(empty)] = "O"
    w = _ttt_winner(b)
    if w:
        st["over"] = True
        await _edit(q, "Bot yutdi!\n" + _ttt_grid(b), _ttt_kb())
        return
    if all(b):
        st["over"] = True
        await _edit(q, "Durang!\n" + _ttt_grid(b), _ttt_kb())
        return
    await _render_ttt(q)


def _ttt_kb():
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([[InlineKeyboardButton("Qayta", callback_data="g:play:tictactoe")]])


async def _g_rps(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Tosh", callback_data="g:rps:rock"), InlineKeyboardButton("Qaychi", callback_data="g:rps:scissors"), InlineKeyboardButton("Qog'oz", callback_data="g:rps:paper")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:rps")],
    ])
    S[_key(q)]["score"] = S[_key(q)].get("score", [0, 0])
    await _edit(q, "Tosh-Qaychi-Qog'oz! Tanlang:", kb)


async def _rps_play(q, u):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    b = random.choice(["rock", "scissors", "paper"])
    beats = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
    if u == b:
        res = "Durang!"
    elif beats[u] == b:
        res = "Yutding!"; st["score"][0] += 1
    else:
        res = "Bot yutdi!"; st["score"][1] += 1
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Tosh", callback_data="g:rps:rock"), InlineKeyboardButton("Qaychi", callback_data="g:rps:scissors"), InlineKeyboardButton("Qog'oz", callback_data="g:rps:paper")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:rps")],
    ])
    await _edit(q, f"{res}\nSen: {u} | Bot: {b}\nHisob {st['score'][0]}:{st['score'][1]}", kb)


async def _g_slot(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Aylantirish", callback_data="g:slot:spin")], [InlineKeyboardButton("Qayta", callback_data="g:play:slot")]])
    await _edit(q, "Slot Machine! Aylantiring:", kb)


async def _slot_spin(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    emo = ["🍒", "🍋", "🍉", "⭐", "7️⃣", "🔔"]
    r = [random.choice(emo) for _ in range(3)]
    msg = " ".join(r)
    if r[0] == r[1] == r[2]:
        msg += "\nJACKPOT! 🎉"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Aylantirish", callback_data="g:slot:spin")], [InlineKeyboardButton("Qayta", callback_data="g:play:slot")]])
    await _edit(q, msg, kb)


async def _g_guess(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.update(n=random.randint(1, 9), tries=0)
    btns = [InlineKeyboardButton(str(i), callback_data=f"g:guess:num:{i}") for i in range(1, 10)]
    kb = _rows(btns, 5) + [[InlineKeyboardButton("Qayta", callback_data="g:play:guess")]]
    await _edit(q, "1 dan 9 gacha sonni toping:", InlineKeyboardMarkup(kb))


async def _guess_num(q, n):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    n = int(n)
    st["tries"] += 1
    if n == st["n"]:
        txt = f"Topding! {st['tries']} urinishda."
    elif n < st["n"]:
        txt = "Kattaroq son kerak ⬆️"
    else:
        txt = "Kichikroq son kerak ⬇️"
    btns = [InlineKeyboardButton(str(i), callback_data=f"g:guess:num:{i}") for i in range(1, 10)]
    kb = _rows(btns, 5) + [[InlineKeyboardButton("Qayta", callback_data="g:play:guess")]]
    await _edit(q, txt, InlineKeyboardMarkup(kb))


async def _g_nim(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.update(count=21, turn="you")
    await _render_nim(q)


def _nim_kb():
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([[InlineKeyboardButton(f"{i} ta olish", callback_data=f"g:nim:take:{i}") for i in (1, 2, 3)]])


async def _render_nim(q):
    st = S[_key(q)]
    await _edit(q, f"Chiroqlar: {st['count']} ta. Qolgan {st['count']} ta. Sening navbating (1-3 ta ol):", _nim_kb())


async def _nim_take(q, n):
    st = S[_key(q)]
    n = min(int(n), st["count"])
    st["count"] -= n
    if st["count"] <= 0:
        await _edit(q, "Sen oxirgi chiroqni olding — yutding! 🎉", _ttt_kb())
        return
    # bot
    take = random.randint(1, min(3, st["count"]))
    st["count"] -= take
    if st["count"] <= 0:
        await _edit(q, f"Bot oxirgi chiroqni oldi ({take} ta) — bot yutdi!", _ttt_kb())
        return
    await _edit(q, f"Sen {n} olding, bot {take} oldi. Qolgan: {st['count']} ta.", _nim_kb())


# ---------- Simulyator ----------
async def _g_tycoon(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("money", 0)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Ishla (+10)", callback_data="g:tycoon:work")], [InlineKeyboardButton("Qayta", callback_data="g:play:tycoon")]])
    await _edit(q, f"Tycoon! Mablag': {st['money']}", kb)


async def _tycoon_work(q):
    st = S[_key(q)]
    st["money"] += 10
    await _g_tycoon(q)


async def _g_farm(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("stage", 0)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Ekish", callback_data="g:farm:plant"), InlineKeyboardButton("Sug'orish", callback_data="g:farm:water"), InlineKeyboardButton("Yig'ish", callback_data="g:farm:harvest")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:farm")],
    ])
    names = ["bo'sh", "ekilgan", "o'sgan", "pishgan"]
    await _edit(q, f"Ferma: {names[st['stage']]}. Mablag': {st.get('money', 0)}", kb)


async def _farm_act(q, a):
    st = S[_key(q)]
    st.setdefault("money", 0)
    if a == "plant" and st["stage"] == 0:
        st["stage"] = 1
    elif a == "water" and st["stage"] == 1:
        st["stage"] = 2
    elif a == "water" and st["stage"] == 2:
        st["stage"] = 3
    elif a == "harvest" and st["stage"] == 3:
        st["stage"] = 0
        st["money"] += 50
    await _g_farm(q)


async def _g_pet(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("happy", 50)
    st.setdefault("food", 50)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Ovqatlantirish", callback_data="g:pet:feed"), InlineKeyboardButton("O'ynash", callback_data="g:pet:play")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:pet")],
    ])
    await _edit(q, f"Uy hayvoni 🐶\nToq: {st['food']}/100\nXursand: {st['happy']}/100", kb)


async def _pet_act(q, a):
    st = S[_key(q)]
    if a == "feed":
        st["food"] = min(100, st["food"] + 20)
    elif a == "play":
        st["happy"] = min(100, st["happy"] + 20)
        st["food"] = max(0, st["food"] - 10)
    await _g_pet(q)


# ---------- Sport ----------
async def _g_racing(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("prog", 0)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Yugurish 🏃", callback_data="g:racing:run")], [InlineKeyboardButton("Qayta", callback_data="g:play:racing")]])
    bar = "🏁" + "▫️" * (st["prog"] // 10) + "🏎️" + "▫️" * (10 - st["prog"] // 10)
    await _edit(q, f"Poyga! {bar}\n{st['prog']}%", kb)


async def _racing_run(q):
    st = S[_key(q)]
    st["prog"] = min(100, st["prog"] + random.randint(8, 20))
    if st["prog"] >= 100:
        st["prog"] = 0
        await _edit(q, "Finish! G'olib bo'lding! 🏆", _ttt_kb())
        return
    await _g_racing(q)


async def _g_boxing(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("php", 100)
    st.setdefault("ehp", 100)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Urish 🥊", callback_data="g:boxing:punch")], [InlineKeyboardButton("Qayta", callback_data="g:play:boxing")]])
    await _edit(q, f"Boks!\nSen: {st['php']} HP\nRaQib: {st['ehp']} HP", kb)


async def _boxing_punch(q):
    st = S[_key(q)]
    st["ehp"] = max(0, st["ehp"] - random.randint(8, 18))
    if st["ehp"] == 0:
        await _edit(q, "RaQibni nokaut qilding! 🏆", _ttt_kb())
        return
    st["php"] = max(0, st["php"] - random.randint(5, 15))
    if st["php"] == 0:
        await _edit(q, "Seni nokaut qilishdi! 💀", _ttt_kb())
        return
    await _g_boxing(q)


async def _g_penalty(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("score", 0)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Urish ⚽", callback_data="g:penalty:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:penalty")]])
    await _edit(q, f"Penalty! Gol: {st['score']}", kb)


async def _penalty_shoot(q):
    st = S[_key(q)]
    if random.random() < 0.6:
        st["score"] += 1
        txt = "GOOOL! ⚽"
    else:
        txt = "Darvozabon saqladi 🧤"
    await _edit(q, f"{txt}\nGol: {st['score']}", InlineKeyboardMarkup([[InlineKeyboardButton("Urish ⚽", callback_data="g:penalty:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:penalty")]]))


async def _g_basket(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("score", 0)
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Otkazma 🏀", callback_data="g:basketball:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:basketball")]])
    await _edit(q, f"Basketbol! Ochko: {st['score']}", kb)


async def _basket_shoot(q):
    st = S[_key(q)]
    pts = random.choice([0, 1, 2, 3])
    st["score"] += pts
    await _edit(q, f"+{pts} ochko!\nJami: {st['score']}", InlineKeyboardMarkup([[InlineKeyboardButton("Otkazma 🏀", callback_data="g:basketball:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:basketball")]]))


# ---------- Puzzle ----------
async def _g_memory(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    base = ["🍎", "🍌", "🍇"]
    st.update(cards=base + base, open=[], matched=[])
    random.shuffle(st["cards"])
    await _render_memory(q)


def _mem_kb(st):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    btns = []
    for i in range(6):
        if i in st["matched"]:
            btns.append(InlineKeyboardButton("✅", callback_data="g:memory:none"))
        elif i in st["open"]:
            btns.append(InlineKeyboardButton(st["cards"][i], callback_data="g:memory:none"))
        else:
            btns.append(InlineKeyboardButton("❓", callback_data=f"g:memory:flip:{i}"))
    return InlineKeyboardMarkup(_rows(btns, 3))


async def _render_memory(q):
    st = S[_key(q)]
    await _edit(q, f"Memory! Juftliklarni toping.\nTopilgan: {len(st['matched'])//2}/3", _mem_kb(st))


async def _memory_flip(q, i):
    st = S[_key(q)]
    i = int(i)
    if i in st["open"] or i in st["matched"]:
        return
    st["open"].append(i)
    if len(st["open"]) == 2:
        a, b = st["open"]
        if st["cards"][a] == st["cards"][b]:
            st["matched"] += [a, b]
            st["open"] = []
            if len(st["matched"]) == 6:
                await _edit(q, "Hammasini topding! 🎉", _ttt_kb())
                return
        else:
            await _edit(q, "Mosh emas...", _mem_kb(st))
            st["open"] = []
            await _render_memory(q)
            return
    await _render_memory(q)


async def _g_scramble(q):
    await _quiz_next(q, "scramble")


async def _g_riddle(q):
    await _quiz_next(q, "riddle")


# ---------- Quiz ----------
async def _g_quiz(q):
    await _quiz_next(q, S[_key(q)]["game"])


QUIZ_DATA = {
    "trivia": [
        ("O'zbekiston poytaxti qaysi?", ["Toshkent", "Samarqand", "Buxoro", "Nukus"], 0),
        ("Yerning tabiiy yo'ldoshi?", ["Quyosh", "Oy", "Mars", "Venera"], 1),
        ("Suvning kimyoviy formulasi?", ["CO2", "H2O", "O2", "NaCl"], 1),
        ("Eng katta okean?", ["Atlantika", "Hind", "Tinch", "Shimoliy"], 2),
        ("Kim \"1001 o'yin\" yozgan?", ["Shekspir", "Afandi", "Navoiy", "Puskin"], 1),
    ],
    "emoji": [
        ("🍎+🍌?", ["Meva", "Hayvon", "Sport", "Rang"], 0),
        ("🐶+🐱?", ["Uy hayvoni", "Qush", "Baliq", "Hasharot"], 0),
        ("⚽+🏀?", ["Sport", "Oziq", "Kiyim", "Soz"], 0),
        ("🚗+✈️?", ["Transport", "O'simlik", "Qurilma", "Ichimlik"], 0),
    ],
    "flag": [
        ("🇺🇿 qaysi davlat?", ["O'zbekiston", "Qozog'iston", "Tojikiston", "Qirg'iziston"], 0),
        ("🇺🇸 qaysi davlat?", ["AQSh", "Buyuk Britaniya", "Kanada", "Avstraliya"], 0),
        ("🇯🇵 qaysi davlat?", ["Yaponiya", "Xitoy", "Koreya", "Vyetnam"], 0),
        ("🇫🇷 qaysi davlat?", ["Fransiya", "Italiya", "Ispaniya", "Germaniya"], 0),
    ],
    "capital": [
        ("Fransiya poytaxti?", ["Parij", "London", "Berlin", "Rim"], 0),
        ("Yaponiya poytaxti?", ["Tokio", "Kioto", "Osaka", "Pekin"], 0),
        ("Italiya poytaxti?", ["Rim", "Milan", "Napol", "Venetsiya"], 0),
        ("Misr poytaxti?", ["Qohira", "Iskandariya", "Luksor", "Giza"], 0),
    ],
    "riddle": [
        ("Yomg'ir yog'anda chiqadigan, quyoshda yo'qoladigan narsa?", ["Soyabon", "Kamalak", "Mushak", "Qush"], 1),
        ("Ichida bor, lekin ko'rinmaydi?", ["Havo", "Tosh", "Suv", "Olov"], 0),
        ("Qanotsiz uchadigan?", ["Vaqt", "Qush", "Samolyot", "Pari"], 0),
    ],
}


def _quiz_make(game):
    if game == "math":
        a, b = random.randint(1, 9), random.randint(1, 9)
        op = random.choice(["+", "-", "*"])
        ans = {"+": a + b, "-": a - b, "*": a * b}[op]
        opts = [ans, ans + 1, ans - 1, ans + 2]
        random.shuffle(opts)
        return (f"{a} {op} {b} = ?", [str(o) for o in opts], opts.index(ans))
    if game == "scramble":
        words = [("olma", "🍎"), ("kitob", "📚"), ("maktab", "🏫"), ("quyosh", "☀️"), ("dengiz", "🌊")]
        w, e = random.choice(words)
        scr = list(w)
        random.shuffle(scr)
        opts = [w, w[::-1], "".join(scr), w + "a"]
        random.shuffle(opts)
        return (f"So'zni yig'ing: {e} ({''.join(scr)})", opts, opts.index(w))
    data = QUIZ_DATA.get(game, QUIZ_DATA["trivia"])
    return random.choice(data)


async def _quiz_next(q, game):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("score", 0)
    question, opts, correct = _quiz_make(game)
    st.update(q=question, opts=opts, correct=correct)
    btns = [InlineKeyboardButton(o, callback_data=f"g:{game}:ans:{i}") for i, o in enumerate(opts)]
    kb = _rows(btns, 2) + [[InlineKeyboardButton("Qayta", callback_data=f"g:play:{game}")]]
    await _edit(q, f"{question}\nBall: {st['score']}", InlineKeyboardMarkup(kb))


async def _quiz_answer(q, game, idx):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    idx = int(idx)
    ok = idx == st["correct"]
    if ok:
        st["score"] += 1
    res = "To'g'ri! ✅" if ok else f"Xato ❌ (To'g'ri: {st['opts'][st['correct']]})"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Keyingi", callback_data=f"g:{game}:next")], [InlineKeyboardButton("Qayta", callback_data=f"g:play:{game}")]])
    await _edit(q, f"{res}\nBall: {st['score']}", kb)


# ---------- Cards ----------
async def _g_blackjack(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    deck = [random.randint(1, 11) for _ in range(6)]
    st.update(player=[deck[0], deck[2]], dealer=[deck[1], deck[3]], done=False, rest=deck[4:])
    await _render_bj(q)


def _bj_val(hand):
    s = sum(hand)
    if s > 21 and 11 in hand:
        s -= 10
    return s


def _bj_kb():
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([[InlineKeyboardButton("Kart a (+1)", callback_data="g:blackjack:hit"), InlineKeyboardButton("To'xtatish", callback_data="g:blackjack:stand")], [InlineKeyboardButton("Qayta", callback_data="g:play:blackjack")]])


async def _render_bj(q):
    st = S[_key(q)]
    await _edit(q, f"Blackjack!\nSen: {st['player']} ({_bj_val(st['player'])})\nDiler: [{st['dealer'][0]}, ?]", _bj_kb())


async def _bj_hit(q):
    st = S[_key(q)]
    st["player"].append(st["rest"].pop())
    if _bj_val(st["player"]) > 21:
        await _edit(q, f"Siz yandidingiz! {st['player']} ({_bj_val(st['player'])})", _ttt_kb())
        return
    await _render_bj(q)


async def _bj_stand(q):
    st = S[_key(q)]
    while _bj_val(st["dealer"]) < 17 and st["rest"]:
        st["dealer"].append(st["rest"].pop())
    p, d = _bj_val(st["player"]), _bj_val(st["dealer"])
    if d > 21 or p > d:
        res = "Yutding! 🎉"
    elif p == d:
        res = "Durang!"
    else:
        res = "Diler yutdi!"
    await _edit(q, f"{res}\nSen: {st['player']} ({p})\nDiler: {st['dealer']} ({d})", _ttt_kb())


async def _g_higherlower(q):
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    st = S[_key(q)]
    st.setdefault("score", 0)
    st.setdefault("cur", random.randint(1, 13))
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Yuqori ⬆️", callback_data="g:higherlower:high"), InlineKeyboardButton("Past ⬇️", callback_data="g:higherlower:low")], [InlineKeyboardButton("Qayta", callback_data="g:play:higherlower")]])
    await _edit(q, f"Yuqori/Past! Hozirgi karta: {st['cur']}\nBall: {st['score']}", kb)


async def _hl_play(q, guess):
    st = S[_key(q)]
    nxt = random.randint(1, 13)
    ok = (guess == "high" and nxt > st["cur"]) or (guess == "low" and nxt < st["cur"])
    if ok:
        st["score"] += 1
        res = f"To'g'ri! Yangi karta: {nxt}"
    else:
        res = f"Xato! Yangi karta: {nxt}. Ball: {st['score']}"
    st["cur"] = nxt
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Yuqori ⬆️", callback_data="g:higherlower:high"), InlineKeyboardButton("Past ⬇️", callback_data="g:higherlower:low")], [InlineKeyboardButton("Qayta", callback_data="g:play:higherlower")]])
    await _edit(q, f"{res}\nHozirgi: {st['cur']}", kb)


# ---------- Router ----------
async def handle_callback(update, context):
    q = update.callback_query
    await q.answer()
    parts = q.data.split(":")
    if len(parts) < 2:
        return
    if parts[1] == "menu":
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        kb = [[InlineKeyboardButton(name, callback_data=f"g:cat:{cid}")] for cid, name in CATS.items()]
        await _edit(q, "O'yinlar! Kategoriyani tanlang:", InlineKeyboardMarkup(kb))
        return
    if parts[1] == "cat":
        await _cat_cb(q, parts[2])
        return
    if parts[1] == "play":
        await start_game(q, parts[2])
        return
    game = parts[1]
    action = parts[2] if len(parts) > 2 else ""
    arg = parts[3] if len(parts) > 3 else None
    st = S.get(_key(q))
    if not st:
        await start_game(q, game)
        return
    if game == "tictactoe" and action == "move":
        await _ttt_move(q, arg)
    elif game == "rps":
        await _rps_play(q, action)
    elif game == "slot":
        await _slot_spin(q)
    elif game == "guess":
        await _guess_num(q, arg)
    elif game == "nim":
        await _nim_take(q, arg)
    elif game == "tycoon":
        await _tycoon_work(q)
    elif game == "farm":
        await _farm_act(q, action)
    elif game == "pet":
        await _pet_act(q, action)
    elif game == "racing":
        await _racing_run(q)
    elif game == "boxing":
        await _boxing_punch(q)
    elif game == "penalty":
        await _penalty_shoot(q)
    elif game == "basketball":
        await _basket_shoot(q)
    elif game == "memory":
        if action == "flip":
            await _memory_flip(q, arg)
    elif game in ("trivia", "math", "emoji", "flag", "capital", "riddle", "scramble"):
        if action == "ans":
            await _quiz_answer(q, game, arg)
        elif action == "next":
            await _quiz_next(q, game)
    elif game == "blackjack":
        if action == "hit":
            await _bj_hit(q)
        elif action == "stand":
            await _bj_stand(q)
    elif game == "higherlower":
        await _hl_play(q, action)
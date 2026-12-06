import logging
import random
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram import InputMediaPhoto

logger = logging.getLogger(__name__)

CATS = {
    "retro": "Retro",
    "sim": "Simulyator",
    "sport": "Sport",
    "puzzle": "Puzzle",
    "quiz": "Quiz",
    "cards": "Cards",
}

GAMES = {
    "tictactoe": ("Tic-Tac-Toe", "retro"),
    "rps": ("Tosh-Qaychi-Qog'oz", "retro"),
    "slot": ("Slot", "retro"),
    "guess": ("Sonni top", "retro"),
    "nim": ("Nim", "retro"),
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
    "emoji": ("Emoji", "quiz"),
    "flag": ("Bayroq", "quiz"),
    "capital": ("Poytaxt", "quiz"),
    "blackjack": ("Blackjack", "cards"),
    "higherlower": ("Yuqori/Past", "cards"),
}

S = {}

W, H = 640, 400
_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "arial.ttf",
]


def _font(sz):
    for p in _FONTS:
        try:
            return ImageFont.truetype(p, sz)
        except Exception:
            continue
    return ImageFont.load_default()


def _base(bg="white"):
    img = Image.new("RGB", (W, H), bg)
    return img, ImageDraw.Draw(img)


def _text(d, xy, s, sz=28, fill="black", center=True):
    f = _font(sz)
    if center:
        b = d.textbbox((0, 0), s, font=f)
        w = b[2] - b[0]
        x = xy[0] - w / 2
        d.text((x, xy[1]), s, font=f, fill=fill)
    else:
        d.text(xy, s, font=f, fill=fill)


def _wrap(d, s, maxw, sz=26):
    f = _font(sz)
    words = s.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textbbox((0, 0), t, font=f)[2] <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _key(q):
    return q.message.message_id


async def _send(bot, chat_id, caption, kb, draw):
    img = draw()
    buf = BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return await bot.send_photo(chat_id=chat_id, photo=buf, caption=caption, reply_markup=kb)


async def _edit(q, caption, kb, draw):
    img = draw()
    buf = BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    try:
        await q.edit_message_media(media=InputMediaPhoto(media=buf, caption=caption), reply_markup=kb)
    except Exception as e:
        logger.error("O'yin media yangilash xatosi: %s", e)
        try:
            await q.edit_message_caption(caption=caption, reply_markup=kb)
        except Exception:
            pass


def _rows(buttons, per=2):
    return [buttons[i:i + per] for i in range(0, len(buttons), per)]


def _again(gk):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Qayta", callback_data=f"g:play:{gk}")]])


async def game_menu(update, context):
    kb = [[InlineKeyboardButton(name, callback_data=f"g:cat:{cid}")] for cid, name in CATS.items()]
    await update.message.reply_text("O'yinlar! Kategoriyani tanlang:", reply_markup=InlineKeyboardMarkup(kb))


async def _cat_cb(q, cid):
    btns = [InlineKeyboardButton(title, callback_data=f"g:play:{gk}") for gk, (title, cat) in GAMES.items() if cat == cid]
    kb = _rows(btns, 2) + [[InlineKeyboardButton("Orqaga", callback_data="g:menu:")]]
    try:
        await q.edit_message_text(f"{CATS[cid]} o'yinlari:", reply_markup=InlineKeyboardMarkup(kb))
    except Exception:
        pass


async def start_game(q, context, gk):
    if gk not in GAMES:
        return
    chat_id = q.message.chat_id
    await _START[gk](context.bot, chat_id)


# ===== Retro =====
async def _s_ttt(bot, chat_id):
    st = {"game": "tictactoe", "board": [""] * 9, "over": False}
    msg = await _send(bot, chat_id, "Tic-Tac-Toe (sen X, bot O)", _ttt_kb(), lambda: _draw_ttt(st))
    S[msg.message_id] = st


def _ttt_kb():
    return InlineKeyboardMarkup(_rows([InlineKeyboardButton(str(i + 1), callback_data=f"g:tictactoe:move:{i}") for i in range(9)], 3) + [[InlineKeyboardButton("Qayta", callback_data="g:play:tictactoe")]])


def _draw_ttt(st):
    img, d = _base()
    b = st["board"]
    for i in (1, 2):
        d.line([(W / 3 * i, 40), (W / 3 * i, H - 40)], fill="black", width=4)
        d.line([(40, H / 3 * i), (W - 40, H / 3 * i)], fill="black", width=4)
    for i, v in enumerate(b):
        if not v:
            continue
        cx = (i % 3) * W / 3 + W / 6
        cy = (i // 3) * H / 3 + H / 6
        col = "blue" if v == "X" else "red"
        if v == "X":
            d.line([(cx - 40, cy - 40), (cx + 40, cy + 40)], fill=col, width=8)
            d.line([(cx - 40, cy + 40), (cx + 40, cy - 40)], fill=col, width=8)
        else:
            d.ellipse([(cx - 45, cy - 45), (cx + 45, cy + 45)], outline=col, width=8)
    return img


def _ttt_winner(b):
    for a, c, e in ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)):
        if b[a] and b[a] == b[c] == b[e]:
            return b[a]
    return None


async def _ttt_move(q, i):
    st = S[_key(q)]
    b = st["board"]
    i = int(i)
    if st["over"] or b[i]:
        return
    b[i] = "X"
    w = _ttt_winner(b)
    if w or all(b):
        st["over"] = True
        await _edit(q, _ttt_res(w, b), _again("tictactoe"), lambda: _draw_ttt(st))
        return
    empty = [k for k, x in enumerate(b) if not x]
    for x in empty:
        b[x] = "O"
        if _ttt_winner(b) == "O":
            break
        b[x] = ""
    else:
        b[random.choice(empty)] = "O"
    w = _ttt_winner(b)
    if w or all(b):
        st["over"] = True
        await _edit(q, _ttt_res(w, b), _again("tictactoe"), lambda: _draw_ttt(st))
        return
    await _edit(q, "Sening navbating", _ttt_kb(), lambda: _draw_ttt(st))


def _ttt_res(w, b):
    return ("Durang!" if not w else ("Yutding! 🎉" if w == "X" else "Bot yutdi!"))


async def _s_rps(bot, chat_id):
    st = {"game": "rps", "score": [0, 0], "last": "Tanlang"}
    msg = await _send(bot, chat_id, "Tosh-Qaychi-Qog'oz", _rps_kb(), lambda: _draw_rps(st))
    S[msg.message_id] = st


def _rps_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Tosh ✊", callback_data="g:rps:rock"), InlineKeyboardButton("Qaychi ✌️", callback_data="g:rps:scissors"), InlineKeyboardButton("Qog'oz ✋", callback_data="g:rps:paper")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:rps")],
    ])


def _draw_rps(st):
    img, d = _base("#f5f5f5")
    _text(d, (W / 2, 30), "Tosh - Qaychi - Qog'oz", 34)
    _text(d, (W / 2, 150), st["last"], 40, "purple")
    _text(d, (W / 2, 280), f"Hisob  {st['score'][0]} : {st['score'][1]}", 34)
    return img


async def _rps_play(q, u):
    st = S[_key(q)]
    names = {"rock": "Tosh", "scissors": "Qaychi", "paper": "Qog'oz"}
    b = random.choice(["rock", "scissors", "paper"])
    beats = {"rock": "scissors", "scissors": "paper", "paper": "rock"}
    if u == b:
        res = "Durang!"
    elif beats[u] == b:
        res = "Yutding!"; st["score"][0] += 1
    else:
        res = "Bot yutdi!"; st["score"][1] += 1
    st["last"] = f"{res}\nSen: {names[u]} | Bot: {names[b]}"
    await _edit(q, st["last"], _rps_kb(), lambda: _draw_rps(st))


async def _s_slot(bot, chat_id):
    st = {"game": "slot", "res": ["?", "?", "?"]}
    msg = await _send(bot, chat_id, "Slot", _slot_kb(), lambda: _draw_slot(st))
    S[msg.message_id] = st


def _slot_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Aylantirish 🎰", callback_data="g:slot:spin")], [InlineKeyboardButton("Qayta", callback_data="g:play:slot")]])


def _draw_slot(st):
    img, d = _base("#222")
    _text(d, (W / 2, 30), "SLOT", 40, "gold")
    xs = [W / 4, W / 2, W * 3 / 4]
    for x, s in zip(xs, st["res"]):
        d.rounded_rectangle([(x - 70, 120), (x + 70, 280)], radius=16, fill="white")
        _text(d, (x, 170), s, 48, "black")
    return img


async def _slot_spin(q):
    st = S[_key(q)]
    emo = ["🍒", "🍋", "🍉", "⭐", "7️⃣", "🔔"]
    st["res"] = [random.choice(emo) for _ in range(3)]
    win = st["res"][0] == st["res"][1] == st["res"][2]
    cap = "JACKPOT! 🎉" if win else "Aylantirish"
    await _edit(q, cap, _slot_kb(), lambda: _draw_slot(st))


async def _s_guess(bot, chat_id):
    st = {"game": "guess", "n": random.randint(1, 9), "tries": 0, "hint": "1-9 top"}
    msg = await _send(bot, chat_id, "Sonni top", _guess_kb(), lambda: _draw_guess(st))
    S[msg.message_id] = st


def _guess_kb():
    return InlineKeyboardMarkup(_rows([InlineKeyboardButton(str(i), callback_data=f"g:guess:num:{i}") for i in range(1, 10)], 5) + [[InlineKeyboardButton("Qayta", callback_data="g:play:guess")]])


def _draw_guess(st):
    img, d = _base("#eef6ff")
    _text(d, (W / 2, 60), "Sonni top (1-9)", 36)
    _text(d, (W / 2, 180), st["hint"], 44, "blue")
    _text(d, (W / 2, 300), f"Urinish: {st['tries']}", 30)
    return img


async def _guess_num(q, n):
    st = S[_key(q)]
    n = int(n)
    st["tries"] += 1
    if n == st["n"]:
        st["hint"] = f"Topding! {st['tries']} urinishda 🎉"
    elif n < st["n"]:
        st["hint"] = "Kattaroq ⬆️"
    else:
        st["hint"] = "Kichikroq ⬇️"
    await _edit(q, st["hint"], _guess_kb(), lambda: _draw_guess(st))


async def _s_nim(bot, chat_id):
    st = {"game": "nim", "count": 21}
    msg = await _send(bot, chat_id, "Nim", _nim_kb(), lambda: _draw_nim(st))
    S[msg.message_id] = st


def _nim_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton(f"{i} ta", callback_data=f"g:nim:take:{i}") for i in (1, 2, 3)]])


def _draw_nim(st):
    img, d = _base("#fff8e1")
    _text(d, (W / 2, 30), f"Chiroqlar: {st['count']}", 34)
    n = min(st["count"], 21)
    for i in range(n):
        x = 60 + (i % 7) * 80
        y = 140 + (i // 7) * 80
        d.ellipse([(x, y), (x + 40, y + 40)], fill="orange")
    return img


async def _nim_take(q, n):
    st = S[_key(q)]
    n = min(int(n), st["count"])
    st["count"] -= n
    if st["count"] <= 0:
        await _edit(q, "Sen oxirgini olding — yutding! 🎉", _again("nim"), lambda: _draw_nim(st))
        return
    take = random.randint(1, min(3, st["count"]))
    st["count"] -= take
    if st["count"] <= 0:
        await _edit(q, "Bot oxirgini oldi — bot yutdi!", _again("nim"), lambda: _draw_nim(st))
        return
    await _edit(q, f"Sen {n}, bot {take}. Qolgan {st['count']}", _nim_kb(), lambda: _draw_nim(st))


# ===== Simulyator =====
async def _s_tycoon(bot, chat_id):
    st = {"game": "tycoon", "money": 0}
    msg = await _send(bot, chat_id, "Tycoon", _tycoon_kb(), lambda: _draw_tycoon(st))
    S[msg.message_id] = st


def _tycoon_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Ishla +10 💰", callback_data="g:tycoon:work")], [InlineKeyboardButton("Qayta", callback_data="g:play:tycoon")]])


def _draw_tycoon(st):
    img, d = _base("#e8f5e9")
    _text(d, (W / 2, 60), "TYCOON", 40, "green")
    _text(d, (W / 2, 180), f"${st['money']}", 60, "green")
    for i in range(min(6, st["money"] // 50)):
        d.ellipse([(80 + i * 80, 300), (130 + i * 80, 350)], fill="gold")
    return img


async def _tycoon_work(q):
    st = S[_key(q)]
    st["money"] += 10
    await _edit(q, f"Mablag': ${st['money']}", _tycoon_kb(), lambda: _draw_tycoon(st))


async def _s_farm(bot, chat_id):
    st = {"game": "farm", "stage": 0, "money": 0}
    msg = await _send(bot, chat_id, "Ferma", _farm_kb(), lambda: _draw_farm(st))
    S[msg.message_id] = st


def _farm_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Ekish 🌱", callback_data="g:farm:plant"), InlineKeyboardButton("Sug'orish 💧", callback_data="g:farm:water"), InlineKeyboardButton("Yig'ish 🌾", callback_data="g:farm:harvest")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:farm")],
    ])


def _draw_farm(st):
    img, d = _base("#f1f8e9")
    _text(d, (W / 2, 30), "FERMA", 36, "green")
    names = ["bo'sh", "ekilgan", "o'sgan", "pishgan"]
    _text(d, (W / 2, 110), names[st["stage"]], 40)
    d.rectangle([(120, 300), (W - 120, 340)], fill="#8d6e63")
    if st["stage"] >= 1:
        d.line([(W / 2, 300), (W / 2, 230)], fill="green", width=6)
    if st["stage"] >= 2:
        d.ellipse([(W / 2 - 30, 190), (W / 2 + 30, 250)], fill="limegreen")
    if st["stage"] >= 3:
        d.ellipse([(W / 2 - 20, 170), (W / 2 + 20, 210)], fill="red")
    _text(d, (W / 2, 355), f"Mablag': {st['money']}", 28)
    return img


async def _farm_act(q, a):
    st = S[_key(q)]
    if a == "plant" and st["stage"] == 0:
        st["stage"] = 1
    elif a == "water" and st["stage"] in (1, 2):
        st["stage"] += 1
    elif a == "harvest" and st["stage"] == 3:
        st["stage"] = 0
        st["money"] += 50
    await _edit(q, "Ferma", _farm_kb(), lambda: _draw_farm(st))


async def _s_pet(bot, chat_id):
    st = {"game": "pet", "happy": 50, "food": 50}
    msg = await _send(bot, chat_id, "Uy hayvoni", _pet_kb(), lambda: _draw_pet(st))
    S[msg.message_id] = st


def _pet_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Ovqat 🍖", callback_data="g:pet:feed"), InlineKeyboardButton("O'ynash 🎾", callback_data="g:pet:play")],
        [InlineKeyboardButton("Qayta", callback_data="g:play:pet")],
    ])


def _draw_pet(st):
    img, d = _base("#fff3e0")
    _text(d, (W / 2, 30), "UY HAYVONI", 34)
    d.ellipse([(W / 2 - 60, 120), (W / 2 + 60, 240)], fill="#a1887f")
    d.ellipse([(W / 2 - 30, 150), (W / 2 - 10, 170)], fill="black")
    d.ellipse([(W / 2 + 10, 150), (W / 2 + 30, 170)], fill="black")
    d.arc([(W / 2 - 20, 180), (W / 2 + 20, 210)], 0, 180, fill="black", width=4)
    for i, (lab, val) in enumerate((("Toq", st["food"]), ("Xursand", st["happy"]))):
        y = 290 + i * 50
        d.rectangle([(120, y), (520, y + 30)], outline="black", width=2)
        d.rectangle([(120, y), (120 + 400 * val / 100, y + 30)], fill="green" if i == 0 else "blue")
        _text(d, (60, y), lab, 22, "black", center=False)
    return img


async def _pet_act(q, a):
    st = S[_key(q)]
    if a == "feed":
        st["food"] = min(100, st["food"] + 20)
    elif a == "play":
        st["happy"] = min(100, st["happy"] + 20)
        st["food"] = max(0, st["food"] - 10)
    await _edit(q, "Uy hayvoni", _pet_kb(), lambda: _draw_pet(st))


# ===== Sport =====
async def _s_racing(bot, chat_id):
    st = {"game": "racing", "prog": 0}
    msg = await _send(bot, chat_id, "Poyga", _racing_kb(), lambda: _draw_racing(st))
    S[msg.message_id] = st


def _racing_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Yugurish 🏃", callback_data="g:racing:run")], [InlineKeyboardButton("Qayta", callback_data="g:play:racing")]])


def _draw_racing(st):
    img, d = _base("#263238")
    d.rectangle([(60, 180), (W - 60, 260)], fill="#455a64")
    for i in range(0, W - 120, 40):
        d.line([(60 + i, 215), (80 + i, 215)], fill="white", width=4)
    cx = 60 + (W - 160) * st["prog"] / 100
    d.rectangle([(cx, 190), (cx + 50, 250)], fill="red")
    d.ellipse([(cx + 5, 245), (cx + 20, 260)], fill="black")
    d.ellipse([(cx + 30, 245), (cx + 45, 260)], fill="black")
    _text(d, (W / 2, 60), f"{st['prog']}%", 40, "white")
    _text(d, (W - 80, 200), "🏁", 28, "white")
    return img


async def _racing_run(q):
    st = S[_key(q)]
    st["prog"] = min(100, st["prog"] + random.randint(8, 20))
    if st["prog"] >= 100:
        st["prog"] = 0
        await _edit(q, "Finish! G'olib! 🏆", _again("racing"), lambda: _draw_racing(st))
        return
    await _edit(q, "Poyga", _racing_kb(), lambda: _draw_racing(st))


async def _s_boxing(bot, chat_id):
    st = {"game": "boxing", "php": 100, "ehp": 100}
    msg = await _send(bot, chat_id, "Boks", _boxing_kb(), lambda: _draw_boxing(st))
    S[msg.message_id] = st


def _boxing_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Urish 🥊", callback_data="g:boxing:punch")], [InlineKeyboardButton("Qayta", callback_data="g:play:boxing")]])


def _draw_boxing(st):
    img, d = _base("#ffebee")
    _text(d, (W / 2, 30), "BOKS", 36, "red")
    for i, (lab, val) in enumerate((("Sen", st["php"]), ("RaQib", st["ehp"]))):
        y = 130 + i * 90
        d.rectangle([(120, y), (520, y + 40)], outline="black", width=2)
        d.rectangle([(120, y), (120 + 400 * val / 100, y + 40)], fill="green" if i == 0 else "red")
        _text(d, (60, y + 5), lab, 24, "black", center=False)
    return img


async def _boxing_punch(q):
    st = S[_key(q)]
    st["ehp"] = max(0, st["ehp"] - random.randint(8, 18))
    if st["ehp"] == 0:
        await _edit(q, "Nokaut! G'olib! 🏆", _again("boxing"), lambda: _draw_boxing(st))
        return
    st["php"] = max(0, st["php"] - random.randint(5, 15))
    if st["php"] == 0:
        await _edit(q, "Nokaut! 💀", _again("boxing"), lambda: _draw_boxing(st))
        return
    await _edit(q, "Boks", _boxing_kb(), lambda: _draw_boxing(st))


async def _s_penalty(bot, chat_id):
    st = {"game": "penalty", "score": 0, "msg": "Urish"}
    msg = await _send(bot, chat_id, "Penalty", _penalty_kb(), lambda: _draw_penalty(st))
    S[msg.message_id] = st


def _penalty_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Urish ⚽", callback_data="g:penalty:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:penalty")]])


def _draw_penalty(st):
    img, d = _base("#e3f2fd")
    d.rectangle([(160, 120), (W - 160, 220)], outline="white", width=6)
    d.ellipse([(W / 2 - 18, 250), (W / 2 + 18, 286)], fill="black")
    _text(d, (W / 2, 40), f"Gol: {st['score']}", 36)
    _text(d, (W / 2, 320), st["msg"], 30, "blue")
    return img


async def _penalty_shoot(q):
    st = S[_key(q)]
    if random.random() < 0.6:
        st["score"] += 1
        st["msg"] = "GOOOL! ⚽"
    else:
        st["msg"] = "Saqladi 🧤"
    await _edit(q, st["msg"], _penalty_kb(), lambda: _draw_penalty(st))


async def _s_basket(bot, chat_id):
    st = {"game": "basketball", "score": 0, "msg": "Otkazma"}
    msg = await _send(bot, chat_id, "Basketbol", _basket_kb(), lambda: _draw_basket(st))
    S[msg.message_id] = st


def _basket_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Otkazma 🏀", callback_data="g:basketball:shoot")], [InlineKeyboardButton("Qayta", callback_data="g:play:basketball")]])


def _draw_basket(st):
    img, d = _base("#fff8e1")
    d.rectangle([(120, 120), (W - 120, 320)], outline="#ff6f00", width=6)
    d.ellipse([(W / 2 - 30, 100), (W / 2 + 30, 160)], outline="#ff6f00", width=6)
    d.ellipse([(W / 2 - 20, 240), (W / 2 + 20, 280)], fill="#ff6f00")
    _text(d, (W / 2, 40), f"Ochko: {st['score']}", 36)
    _text(d, (W / 2, 340), st["msg"], 28, "orange")
    return img


async def _basket_shoot(q):
    st = S[_key(q)]
    pts = random.choice([0, 1, 2, 3])
    st["score"] += pts
    st["msg"] = f"+{pts} ochko!"
    await _edit(q, st["msg"], _basket_kb(), lambda: _draw_basket(st))


# ===== Puzzle =====
async def _s_memory(bot, chat_id):
    base = ["🍎", "🍌", "🍇"]
    cards = base + base
    random.shuffle(cards)
    st = {"game": "memory", "cards": cards, "open": [], "matched": []}
    msg = await _send(bot, chat_id, "Memory", _mem_kb(st), lambda: _draw_memory(st))
    S[msg.message_id] = st


def _mem_kb(st):
    btns = []
    for i in range(6):
        if i in st["matched"]:
            btns.append(InlineKeyboardButton("✅", callback_data="g:memory:none"))
        elif i in st["open"]:
            btns.append(InlineKeyboardButton(st["cards"][i], callback_data="g:memory:none"))
        else:
            btns.append(InlineKeyboardButton("❓", callback_data=f"g:memory:flip:{i}"))
    return InlineKeyboardMarkup(_rows(btns, 3) + [[InlineKeyboardButton("Qayta", callback_data="g:play:memory")]])


def _draw_memory(st):
    img, d = _base("#ede7f6")
    for i in range(6):
        r, c = divmod(i, 3)
        x, y = 80 + c * 170, 90 + r * 150
        show = i in st["matched"] or i in st["open"]
        d.rounded_rectangle([(x, y), (x + 130, y + 120)], radius=12, fill="white" if show else "#7e57c2", outline="black", width=2)
        if show:
            _text(d, (x + 65, y + 40), st["cards"][i], 40)
        else:
            _text(d, (x + 65, y + 40), "?", 40, "white")
    _text(d, (W / 2, 20), f"Topilgan: {len(st['matched']) // 2}/3", 26)
    return img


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
                await _edit(q, "Hammasini topding! 🎉", _again("memory"), lambda: _draw_memory(st))
                return
        else:
            await _edit(q, "Mosh emas", _mem_kb(st), lambda: _draw_memory(st))
            st["open"] = []
            return
    await _edit(q, "Memory", _mem_kb(st), lambda: _draw_memory(st))


# ===== Quiz (vizual karta) =====
QUIZ_DATA = {
    "trivia": [
        ("O'zbekiston poytaxti qaysi?", ["Toshkent", "Samarqand", "Buxoro", "Nukus"], 0),
        ("Yerning tabiiy yo'ldoshi?", ["Quyosh", "Oy", "Mars", "Venera"], 1),
        ("Suvning kimyoviy formulasi?", ["CO2", "H2O", "O2", "NaCl"], 1),
        ("Eng katta okean?", ["Atlantika", "Hind", "Tinch", "Shimoliy"], 2),
    ],
    "emoji": [
        ("🍎 + 🍌 bu nima?", ["Meva", "Hayvon", "Sport", "Rang"], 0),
        ("🐶 + 🐱 bu nima?", ["Uy hayvoni", "Qush", "Baliq", "Hasharot"], 0),
        ("⚽ + 🏀 bu nima?", ["Sport", "Oziq", "Kiyim", "Soz"], 0),
    ],
    "flag": [
        ("🇺🇿 qaysi davlat?", ["O'zbekiston", "Qozog'iston", "Tojikiston", "Qirg'iziston"], 0),
        ("🇺🇸 qaysi davlat?", ["AQSh", "Britaniya", "Kanada", "Avstraliya"], 0),
        ("🇯🇵 qaysi davlat?", ["Yaponiya", "Xitoy", "Koreya", "Vyetnam"], 0),
    ],
    "capital": [
        ("Fransiya poytaxti?", ["Parij", "London", "Berlin", "Rim"], 0),
        ("Yaponiya poytaxti?", ["Tokio", "Kioto", "Osaka", "Pekin"], 0),
        ("Italiya poytaxti?", ["Rim", "Milan", "Napol", "Venetsiya"], 0),
    ],
    "riddle": [
        ("Yomg'irda chiqadigan, quyoshda yo'qoladigan?", ["Soyabon", "Kamalak", "Mushak", "Qush"], 1),
        ("Ichida bor, lekin ko'rinmaydi?", ["Havo", "Tosh", "Suv", "Olov"], 0),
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
        words = [("olma", "🍎"), ("kitob", "📚"), ("maktab", "🏫"), ("quyosh", "☀️")]
        w, e = random.choice(words)
        scr = list(w)
        random.shuffle(scr)
        opts = [w, w[::-1], "".join(scr), w + "a"]
        random.shuffle(opts)
        return (f"So'zni yig'ing: {e}", [o for o in opts], opts.index(w))
    return random.choice(QUIZ_DATA.get(game, QUIZ_DATA["trivia"]))


def _draw_quiz(st):
    img, d = _base("#e0f7fa")
    d.rounded_rectangle([(40, 40), (W - 40, H - 40)], radius=20, outline="#00838f", width=4)
    lines = _wrap(d, st["q"], W - 140, 30)
    y = 90
    for ln in lines:
        _text(d, (W / 2, y), ln, 30)
        y += 44
    _text(d, (W / 2, H - 90), f"Ball: {st['score']}", 28, "#00838f")
    return img


async def _quiz_start(bot, chat_id, game):
    st = {"game": game, "score": 0}
    question, opts, correct = _quiz_make(game)
    st.update(q=question, opts=opts, correct=correct)
    kb = _rows([InlineKeyboardButton(o, callback_data=f"g:{game}:ans:{i}") for i, o in enumerate(opts)], 2) + [[InlineKeyboardButton("Qayta", callback_data=f"g:play:{game}")]]
    msg = await _send(bot, chat_id, question, InlineKeyboardMarkup(kb), lambda: _draw_quiz(st))
    S[msg.message_id] = st


async def _quiz_next(q, game):
    st = S[_key(q)]
    question, opts, correct = _quiz_make(game)
    st.update(q=question, opts=opts, correct=correct)
    kb = _rows([InlineKeyboardButton(o, callback_data=f"g:{game}:ans:{i}") for i, o in enumerate(opts)], 2) + [[InlineKeyboardButton("Qayta", callback_data=f"g:play:{game}")]]
    await _edit(q, question, InlineKeyboardMarkup(kb), lambda: _draw_quiz(st))


async def _quiz_answer(q, game, idx):
    st = S[_key(q)]
    idx = int(idx)
    ok = idx == st["correct"]
    if ok:
        st["score"] += 1
    st["q"] = ("To'g'ri! ✅" if ok else f"Xato ❌ To'g'ri: {st['opts'][st['correct']]}")
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("Keyingi", callback_data=f"g:{game}:next")], [InlineKeyboardButton("Qayta", callback_data=f"g:play:{game}")]])
    await _edit(q, st["q"], kb, lambda: _draw_quiz(st))


# ===== Cards =====
async def _s_blackjack(bot, chat_id):
    deck = [random.randint(1, 11) for _ in range(8)]
    st = {"game": "blackjack", "player": [deck[0], deck[2]], "dealer": [deck[1], deck[3]], "rest": deck[4:]}
    msg = await _send(bot, chat_id, "Blackjack", _bj_kb(), lambda: _draw_bj(st))
    S[msg.message_id] = st


def _bj_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Karta +1", callback_data="g:blackjack:hit"), InlineKeyboardButton("To'xtatish", callback_data="g:blackjack:stand")], [InlineKeyboardButton("Qayta", callback_data="g:play:blackjack")]])


def _bj_val(hand):
    s = sum(hand)
    if s > 21 and 11 in hand:
        s -= 10
    return s


def _draw_bj(st):
    img, d = _base("#1b5e20")
    _text(d, (W / 2, 20), f"Sen: {_bj_val(st['player'])}   Diler: {_bj_val(st['dealer'])}", 30, "white")
    for i, v in enumerate(st["player"]):
        x = 120 + i * 90
        d.rounded_rectangle([(x, 120), (x + 70, 220)], radius=8, fill="white")
        _text(d, (x + 35, 150), str(v), 30, "black")
    for i, v in enumerate(st["dealer"]):
        x = 120 + i * 90
        d.rounded_rectangle([(x, 260), (x + 70, 360)], radius=8, fill="white")
        _text(d, (x + 35, 290), str(v) if i > 0 or st["rest"] == [] else "?", 30, "black")
    return img


async def _bj_hit(q):
    st = S[_key(q)]
    if not st["rest"]:
        return
    st["player"].append(st["rest"].pop())
    if _bj_val(st["player"]) > 21:
        await _edit(q, "Yanditeracy! 💥", _again("blackjack"), lambda: _draw_bj(st))
        return
    await _edit(q, "Blackjack", _bj_kb(), lambda: _draw_bj(st))


async def _bj_stand(q):
    st = S[_key(q)]
    while _bj_val(st["dealer"]) < 17 and st["rest"]:
        st["dealer"].append(st["rest"].pop())
    p, dl = _bj_val(st["player"]), _bj_val(st["dealer"])
    res = "Yutding! 🎉" if (dl > 21 or p > dl) else ("Durang!" if p == dl else "Diler yutdi!")
    await _edit(q, res, _again("blackjack"), lambda: _draw_bj(st))


async def _s_higherlower(bot, chat_id):
    st = {"game": "higherlower", "score": 0, "cur": random.randint(1, 13)}
    msg = await _send(bot, chat_id, "Yuqori/Past", _hl_kb(), lambda: _draw_hl(st))
    S[msg.message_id] = st


def _hl_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("Yuqori ⬆️", callback_data="g:higherlower:high"), InlineKeyboardButton("Past ⬇️", callback_data="g:higherlower:low")], [InlineKeyboardButton("Qayta", callback_data="g:play:higherlower")]])


def _draw_hl(st):
    img, d = _base("#fce4ec")
    d.rounded_rectangle([(W / 2 - 90, 90), (W / 2 + 90, 290)], radius=16, fill="white", outline="#c2185b", width=4)
    _text(d, (W / 2, 160), str(st["cur"]), 60, "#c2185b")
    _text(d, (W / 2, 320), f"Ball: {st['score']}", 30)
    return img


async def _hl_play(q, guess):
    st = S[_key(q)]
    nxt = random.randint(1, 13)
    ok = (guess == "high" and nxt > st["cur"]) or (guess == "low" and nxt < st["cur"])
    if ok:
        st["score"] += 1
    st["cur"] = nxt
    await _edit(q, f"{'To\'g\'ri!' if ok else 'Xato!'}", _hl_kb(), lambda: _draw_hl(st))


_START = {
    "tictactoe": _s_ttt, "rps": _s_rps, "slot": _s_slot, "guess": _s_guess, "nim": _s_nim,
    "tycoon": _s_tycoon, "farm": _s_farm, "pet": _s_pet,
    "racing": _s_racing, "boxing": _s_boxing, "penalty": _s_penalty, "basketball": _s_basket,
    "memory": _s_memory, "blackjack": _s_blackjack, "higherlower": _s_higherlower,
    "trivia": lambda b, c: _quiz_start(b, c, "trivia"),
    "math": lambda b, c: _quiz_start(b, c, "math"),
    "emoji": lambda b, c: _quiz_start(b, c, "emoji"),
    "flag": lambda b, c: _quiz_start(b, c, "flag"),
    "capital": lambda b, c: _quiz_start(b, c, "capital"),
    "riddle": lambda b, c: _quiz_start(b, c, "riddle"),
    "scramble": lambda b, c: _quiz_start(b, c, "scramble"),
}


async def handle_callback(update, context):
    q = update.callback_query
    await q.answer()
    parts = q.data.split(":")
    if len(parts) < 2:
        return
    if parts[1] == "menu":
        kb = [[InlineKeyboardButton(name, callback_data=f"g:cat:{cid}")] for cid, name in CATS.items()]
        try:
            await q.edit_message_text("O'yinlar! Kategoriyani tanlang:", reply_markup=InlineKeyboardMarkup(kb))
        except Exception:
            pass
        return
    if parts[1] == "cat":
        await _cat_cb(q, parts[2])
        return
    if parts[1] == "play":
        await start_game(q, context, parts[2])
        return
    game = parts[1]
    action = parts[2] if len(parts) > 2 else ""
    arg = parts[3] if len(parts) > 3 else None
    st = S.get(_key(q))
    if not st:
        await start_game(q, context, game)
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
    elif game == "memory" and action == "flip":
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
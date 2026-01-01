import asyncio
import logging
import random
from html import escape

from aiogram import Bot, Dispatcher, types, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from typing import Callable, Dict, Any, Awaitable

TOKEN = "8534701661:AAEENoYxzoK-oQKNFkPY1isELJYqJsnDfhU"
ADMIN_ID = 8146942505
ADMINS = [8146942505]
LOG_CHANNEL = -1003524500522

bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- HOLATLAR ---
class GameStates(StatesGroup):
    waiting_for_custom_bet = State()
    waiting_for_withdraw_amount = State()

class AdminStates(StatesGroup):
    waiting_for_broadcast = State()
    waiting_for_user_id_balance = State()
    waiting_for_amount_balance = State()
    waiting_for_user_id_block = State()

users_data = {}
banned_users = set()

def get_user_data(user_id):
    if user_id not in users_data:
        users_data[user_id] = {
            "balance": 100.0,
            "games_count": 0,
            "total_won": 0.0,
            "current_emoji": None,
            "mine_game": None
        }
    return users_data[user_id]


# --- MIDDLEWARE ---
class BanMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[types.TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: types.TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        if isinstance(event, (types.Message, types.CallbackQuery)):
            user_id = event.from_user.id
            if user_id in banned_users:
                if isinstance(event, types.Message):
                    await event.answer("❌ Siz botdan bloklangansiz!")
                else:
                    await event.answer("❌ Siz bloklangansiz!", show_alert=True)
                return
        return await handler(event, data)

dp.message.middleware(BanMiddleware())
dp.callback_query.middleware(BanMiddleware())


# --- KLAVIATURALAR ---
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🎲 O'yinlar")],
        [KeyboardButton(text="💼 Balans"), KeyboardButton(text="👤 Profil")]
    ],
    resize_keyboard=True
)

admin_menu = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="📢 Xabar yuborish", callback_data="admin_broadcast")],
    [InlineKeyboardButton(text="💰 Balansni tahrirlash", callback_data="admin_edit_balance")],
    [InlineKeyboardButton(text="🚫 Bloklash / Chiqarish", callback_data="admin_block_user")],
    [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats")]
])


def get_games_kb():
    buttons = [
        [InlineKeyboardButton(text="⚽️ Futbol", callback_data="set_⚽"),
         InlineKeyboardButton(text="🏀 Basketbol", callback_data="set_🏀")],
        [InlineKeyboardButton(text="💣 Minalar", callback_data="mine_setup"),
         InlineKeyboardButton(text="🎰 Slot", callback_data="set_🎰")],
        [InlineKeyboardButton(text="🎳 Bouling", callback_data="set_🎳"),
         InlineKeyboardButton(text="🎯 Darts", callback_data="set_🎯")],
        [InlineKeyboardButton(text="🎲 Kubik", callback_data="set_🎲")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_mines_board(game_data, game_over=False, show_mines=False):
    buttons = []
    for i in range(25):
        if i in game_data["revealed"]:
            text = "💎"
        elif show_mines and i in game_data["mines"]:
            text = "💣"
        else:
            text = "❓"

        callback = "noop" if game_over or i in game_data["revealed"] else f"mineclick_{i}"
        buttons.append(InlineKeyboardButton(text=text, callback_data=callback))

    kb_rows = [buttons[i:i+5] for i in range(0, 25, 5)]
    if not game_over:
        current_win = round(game_data['amount'] * game_data['current_coeff'], 2)
        kb_rows.append([InlineKeyboardButton(text=f"💰 Pulni olish ({current_win} ⭐)", callback_data="mine_cashout")])
    return InlineKeyboardMarkup(inline_keyboard=kb_rows)


# --- ADMIN PANEL ---
@dp.message(Command("admin"), F.from_user.id.in_(ADMINS))
async def admin_panel(message: types.Message):
    await message.answer("🛠 Admin panel:", reply_markup=admin_menu)

@dp.callback_query(F.data == "admin_stats", F.from_user.id.in_(ADMINS))
async def admin_stats(call: types.CallbackQuery):
    text = f"📊 Statistika:\n👤 Users: {len(users_data)}\n🚫 Banned: {len(banned_users)}"
    await call.message.answer(text)
    await call.answer()


# --- O'YIN MANTIQI ---
async def start_game_logic(message, user, emoji, amount):
    if user['balance'] < amount:
        await message.answer(f"❌ Mablag' yetarli emas! Balans: {user['balance']} ⭐")
        return

    if emoji and emoji.startswith("MINE_"):
        count = int(emoji.split("_")[1])
        user['balance'] -= amount
        user['games_count'] += 1
        mines = random.sample(list(range(25)), count)
        user["mine_game"] = {
            "amount": amount,
            "mine_count": count,
            "mines": mines,
            "revealed": [],
            "current_coeff": 1.0
        }
        await message.answer(
            f"💣 Minalar boshlandi! Stavka: {amount} ⭐",
            reply_markup=get_mines_board(user["mine_game"])
        )
        return

    user['balance'] -= amount
    user['games_count'] += 1

    msg = await message.answer_dice(emoji=emoji)
    value = msg.dice.value
    await asyncio.sleep(4)

    win = False
    coeff = 2.0

    if emoji == "⚽":
        coeff = 1.42; win = value >= 3
    elif emoji == "🏀":
        coeff = 1.7; win = value >= 4
    elif emoji in ["🎳", "🎯", "🎲"]:
        coeff = 2.5; win = value == 6
    elif emoji == "🎰":
        if value == 64:
            coeff = 10.0; win = True
        elif value in [1, 22, 43]:
            coeff = 3.0; win = True

    if win:
        win_amount = round(amount * coeff, 2)
        user['balance'] += win_amount
        user['total_won'] += win_amount
        await message.answer(f"🎉 G'ALABA! +{win_amount} ⭐")
    else:
        await message.answer("❌ MAG'LUBIYAT!")

    await message.answer(f"Balans: {round(user['balance'], 2)} ⭐", reply_markup=main_menu)


# --- CALLBACK HANDLERS ---
@dp.callback_query(F.data.startswith("set_") | F.data.startswith("minescount_"))
async def select_bet(call: types.CallbackQuery):
    data = call.data.split("_")[1]
    user = get_user_data(call.from_user.id)
    user["current_emoji"] = f"MINE_{data}" if "minescount" in call.data else data

    bet_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1 ⭐", callback_data="play_1"),
         InlineKeyboardButton(text="5 ⭐", callback_data="play_5")],
        [InlineKeyboardButton(text="10 ⭐", callback_data="play_10"),
         InlineKeyboardButton(text="20 ⭐", callback_data="play_20")],
        [InlineKeyboardButton(text="50 ⭐", callback_data="play_50"),
         InlineKeyboardButton(text="➕ Boshqa", callback_data="custom_bet")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_to_games")]
    ])

    await call.message.edit_text(f"Stavka tanlang ({data}):", reply_markup=bet_kb)


@dp.callback_query(F.data.startswith("play_"))
async def play_btn(call: types.CallbackQuery):
    amount = int(call.data.split("_")[1])
    user = get_user_data(call.from_user.id)
    await call.message.delete()
    await start_game_logic(call.message, user, user["current_emoji"], amount)


# --- YECHISH SO'ROVI ---
@dp.callback_query(F.data == "withdraw_start")
async def withdraw_process_start(call: types.CallbackQuery, state: FSMContext):
    user = get_user_data(call.from_user.id)

    if user['balance'] < 50:
        await call.answer("Minimal yechish 50 ⭐. Balansingiz yetarli emas!", show_alert=True)
        return

    await call.message.answer("📤 Qancha stars yechishni xohlaysiz?\nMinimum: 50 ⭐")
    await state.set_state(GameStates.waiting_for_withdraw_amount)
    await call.answer()


@dp.message(GameStates.waiting_for_withdraw_amount)
async def process_withdraw_request(message: types.Message, state: FSMContext):

    if message.text.startswith('/'):
        await state.clear()
        return

    if not message.text.isdigit():
        return await message.answer("❌ Iltimos, faqat raqam yozing!")

    amount = int(message.text)
    user = get_user_data(message.from_user.id)

    if amount < 50:
        return await message.answer("❌ Minimal yechish 50 ⭐!")
    if user['balance'] < amount:
        return await message.answer("❌ Balans yetarli emas!")

    if message.from_user.username:
        user_mention = f"@{message.from_user.username}"
    else:
        user_mention = (
            f"<a href=\"tg://user?id={message.from_user.id}\">"
            f"{escape(message.from_user.full_name)}</a>"
        )

    msg = (
        "📩 <b>Yangi yechish so'rovi!</b>\n\n"
        f"👤 Foydalanuvchi: {escape(message.from_user.full_name)}\n"
        f"🔗 Username: {user_mention}\n"
        f"🆔 ID: <code>{message.from_user.id}</code>\n"
        f"💰 Summa: {amount} ⭐"
    )

    # --- ADMIN TUGMALARI ---
    approve_kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="✅ Tasdiqlash",
            callback_data=f"wd_ok_{message.from_user.id}_{amount}"
        ),
        InlineKeyboardButton(
            text="❌ Bekor qilish",
            callback_data=f"wd_no_{message.from_user.id}_{amount}"
        )
    ]])

    try:
        await bot.send_message(LOG_CHANNEL, msg, reply_markup=approve_kb, parse_mode="HTML")

        user['balance'] -= amount

        await message.answer(
            f"✅ So'rov jo'natildi! {amount} ⭐ balansingizdan chegirildi."
        )

        await state.clear()

    except Exception as e:
        logging.error(f"Zayavka yuborishda xatolik: {e}")
        await state.clear()
        await message.answer(
            "❌ Xatolik yuz berdi. Kanal ID yoki admin huquqlarini tekshiring."
        )


# --- ADMIN TASDIQLASH ---
@dp.callback_query(F.data.startswith("wd_ok_"), F.from_user.id.in_(ADMINS))
async def approve_withdraw(call: types.CallbackQuery):
    _, _, uid, amount = call.data.split("_")
    uid = int(uid)
    amount = int(amount)

    try:
        await bot.send_message(
            uid,
            f"✅ To'lov tasdiqlandi!\n💳 {amount} ⭐ muvaffaqiyatli yechildi."
        )

        await call.message.edit_text("✔️ To'lov tasdiqlandi (foydalanuvchiga xabar yuborildi)")
        await call.answer("Tasdiqlandi")

    except:
        await call.answer("Foydalanuvchiga xabar yuborib bo‘lmadi", show_alert=True)


@dp.callback_query(F.data.startswith("wd_no_"), F.from_user.id.in_(ADMINS))
async def cancel_withdraw(call: types.CallbackQuery):
    _, _, uid, amount = call.data.split("_")
    uid = int(uid)
    amount = int(amount)

    user = get_user_data(uid)
    user["balance"] += amount

    try:
        await bot.send_message(
            uid,
            f"⚠️ To'lov rad etildi.\n🔁 {amount} ⭐ balansingizga qaytarildi."
        )

    except:
        pass

    await call.message.edit_text("⛔ To'lov bekor qilindi, pul qaytarildi")
    await call.answer("Bekor qilindi")


# --- MINA O'YINI ---
@dp.callback_query(F.data.startswith("mineclick_"))
async def mine_click(call: types.CallbackQuery):
    user = get_user_data(call.from_user.id)
    game = user.get("mine_game")
    if not game:
        return

    cell = int(call.data.split("_")[1])

    if cell in game["mines"]:
        await call.message.edit_text(
            "💥 BOOM! Yutqazdingiz.",
            reply_markup=get_mines_board(game, True, True)
        )
        user["mine_game"] = None
    else:
        game["revealed"].append(cell)
        game["current_coeff"] = round(game["current_coeff"] + (game["mine_count"] / 10), 2)
        await call.message.edit_reply_markup(reply_markup=get_mines_board(game))


@dp.callback_query(F.data == "mine_cashout")
async def mine_cashout(call: types.CallbackQuery):
    user = get_user_data(call.from_user.id)
    game = user.get("mine_game")
    if not game:
        return

    win = round(game["amount"] * game["current_coeff"], 2)
    user["balance"] += win
    user["total_won"] += win

    await call.message.edit_text(
        f"✅ G'ALABA!\nYutuq: {win} ⭐",
        reply_markup=get_mines_board(game, True, False)
    )

    user["mine_game"] = None


# --- ASOSIY BUYRUQLAR ---
@dp.message(Command("start"))
async def start_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    user = get_user_data(message.from_user.id)

    await message.answer(
        f"🥳 Xush kelibsiz!\nBalans: {user['balance']} ⭐",
        reply_markup=main_menu
    )


@dp.message(F.text == "💼 Balans")
async def show_balance(message: types.Message):
    user = get_user_data(message.from_user.id)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 To'ldirish", callback_data="top_up"),
         InlineKeyboardButton(text="📤 Yechish", callback_data="withdraw_start")]
    ])

    await message.answer(
        f"💼 Balans: {round(user['balance'], 2)} ⭐",
        reply_markup=kb
    )


@dp.callback_query(F.data == "top_up")
async def top_up_call(call: types.CallbackQuery):
    await call.message.answer("💳 To'ldirish uchun admin bilan bog'laning: @bran_support")
    await call.answer()


@dp.message(F.text == "👤 Profil")
async def show_profile(message: types.Message):
    user = get_user_data(message.from_user.id)

    await message.answer(
        f"👤 Profil:\n\n"
        f"💰 Balans: {user['balance']} ⭐\n"
        f"🎮 O'yinlar: {user['games_count']}\n"
        f"🏆 Yutuq: {round(user['total_won'], 2)} ⭐"
    )


@dp.message(F.text == "🎲 O'yinlar")
async def show_games(message: types.Message):
    await message.answer("🕹 O'yinni tanlang:", reply_markup=get_games_kb())


@dp.callback_query(F.data == "mine_setup")
async def mine_setup(call: types.CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{m} 💣", callback_data=f"minescount_{m}") for m in [3, 5, 7]],
        [InlineKeyboardButton(text=f"{m} 💣", callback_data=f"minescount_{m}") for m in [10, 15, 20]],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back_to_games")]
    ])

    await call.message.edit_text("💣 Minalar sonini tanlang:", reply_markup=kb)


@dp.callback_query(F.data == "custom_bet")
async def custom_bet(call: types.CallbackQuery, state: FSMContext):
    await call.message.answer("✍️ Summani yozing:")
    await state.set_state(GameStates.waiting_for_custom_bet)


@dp.message(GameStates.waiting_for_custom_bet)
async def process_custom(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        return

    user = get_user_data(message.from_user.id)
    await state.clear()

    await start_game_logic(message, user, user["current_emoji"], int(message.text))


@dp.callback_query(F.data == "back_to_games")
async def back(call: types.CallbackQuery):
    await call.message.edit_text("🕹 O'yinni tanlang:", reply_markup=get_games_kb())


# --- ADMIN FUNKSIYALARI ---
@dp.callback_query(F.data == "admin_broadcast", F.from_user.id.in_(ADMINS))
async def start_broadcast(call: types.CallbackQuery, state: FSMContext):
    await call.message.answer("📝 Xabarni yozing:")
    await state.set_state(AdminStates.waiting_for_broadcast)


@dp.message(AdminStates.waiting_for_broadcast, F.from_user.id.in_(ADMINS))
async def process_broadcast(message: types.Message, state: FSMContext):
    count = 0
    for uid in list(users_data.keys()):
        try:
            await bot.send_message(uid, message.text)
            count += 1
        except:
            continue

    await message.answer(f"✅ {count} kishiga yuborildi")
    await state.clear()


@dp.callback_query(F.data == "admin_edit_balance", F.from_user.id.in_(ADMINS))
async def edit_bal(call: types.CallbackQuery, state: FSMContext):
    await call.message.answer("🆔 User ID:")
    await state.set_state(AdminStates.waiting_for_user_id_balance)


@dp.message(AdminStates.waiting_for_user_id_balance, F.from_user.id.in_(ADMINS))
async def process_bid(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        return await message.answer("ID raqam bo'lishi kerak")

    await state.update_data(tid=int(message.text))
    await message.answer("💰 Qo'shiladigan/Ayriladigan summa:")
    await state.set_state(AdminStates.waiting_for_amount_balance)


@dp.message(AdminStates.waiting_for_amount_balance, F.from_user.id.in_(ADMINS))
async def process_bamt(message: types.Message, state: FSMContext):
    try:
        data = await state.get_data()
        user = get_user_data(data['tid'])
        user['balance'] += float(message.text)

        await message.answer(
            f"✅ Balans o'zgardi. Yangi balans: {user['balance']} ⭐"
        )

        await state.clear()

    except:
        await message.answer("Xato! Raqam kiriting.")


@dp.callback_query(F.data == "admin_block_user", F.from_user.id.in_(ADMINS))
async def block_u(call: types.CallbackQuery, state: FSMContext):
    await call.message.answer("🆔 Bloklanadigan User ID:")
    await state.set_state(AdminStates.waiting_for_user_id_block)


@dp.message(AdminStates.waiting_for_user_id_block, F.from_user.id.in_(ADMINS))
async def process_bl(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        return

    uid = int(message.text)

    if uid in banned_users:
        banned_users.remove(uid)
        await message.answer("Blokdan chiqdi")
    else:
        banned_users.add(uid)
        await message.answer("Bloklandi")

    await state.clear()


async def main():
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

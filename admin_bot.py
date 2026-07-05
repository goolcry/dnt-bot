"""
DNT ELITE — ADMIN BOT
Administrator bot for managing products, verifying payments, and releasing accounts
"""

import asyncio
import logging
import os
import re
import secrets
from datetime import datetime

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton, Message, CallbackQuery, FSInputFile
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode

from config import ADMIN_BOT_TOKEN, USER_BOT_TOKEN, USDT_ADDRESS, BINANCE_ID, BYBIT_ID, ADMIN_IDS, PRODUCT_IMAGES_DIR
from database import Database

user_bot = Bot(token=USER_BOT_TOKEN)

# =====================================================
# SETUP
# =====================================================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

db = Database()
os.makedirs(PRODUCT_IMAGES_DIR, exist_ok=True)

storage = MemoryStorage()
bot = Bot(token=ADMIN_BOT_TOKEN)
dp = Dispatcher(storage=storage)

# =====================================================
# STATE MACHINE
# =====================================================

class AddProduct(StatesGroup):
    name = State()
    description = State()
    price = State()
    stock = State()
    warranty = State()
    image = State()

class AddAccount(StatesGroup):
    product_id = State()
    email = State()
    password = State()
    twofa = State()
    recovery = State()
    notes = State()

class OrderApproval(StatesGroup):
    order_id = State()
    credentials = State()

# =====================================================
# HELPER FUNCTIONS
# =====================================================

def format_price(amount: float) -> str:
    return f"${amount:,.2f}"

def is_admin(user_id: int) -> bool:
    """Check if user is admin"""
    return user_id in ADMIN_IDS

def parse_admin_credentials(text: str) -> dict[str, str | None]:
    """Parse admin-provided account credentials from freeform text."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    credentials = {'email': None, 'password': None, 'twofa': None}

    for line in lines:
        if ':' in line:
            key, value = line.split(':', 1)
            key = key.strip().lower()
            value = value.strip()

            if key in ('email', 'e', 'login', 'username'):
                credentials['email'] = value
            elif key in ('password', 'pass', 'pwd'):
                credentials['password'] = value
            elif key in ('2fa', 'twofa', '2fa code', 'twofa code', 'code'):
                credentials['twofa'] = value
            continue

        parts = [part.strip() for part in re.split(r'[\|/]+', line) if part.strip()]
        if len(parts) >= 2:
            if credentials['email'] is None:
                credentials['email'] = parts[0]
            if credentials['password'] is None:
                credentials['password'] = parts[1]
            if len(parts) >= 3 and credentials['twofa'] is None:
                credentials['twofa'] = parts[2]

    if not credentials['email'] or not credentials['password']:
        tokens = [token.strip() for token in re.split(r'[\n\|/]+', text) if token.strip()]
        if len(tokens) >= 2:
            credentials['email'] = credentials['email'] or tokens[0]
            credentials['password'] = credentials['password'] or tokens[1]
            if len(tokens) >= 3:
                credentials['twofa'] = credentials['twofa'] or tokens[2]

    return credentials

async def check_admin(callback: CallbackQuery) -> bool:
    """Verify admin and show alert if not"""
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Admin only!", show_alert=True)
        return False
    return True

def create_admin_menu() -> InlineKeyboardMarkup:
    """Admin dashboard menu"""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="➕ Add Product", callback_data="admin_add_product"),
        InlineKeyboardButton(text="📋 Pending Orders", callback_data="admin_pending")
    )
    builder.row(
        InlineKeyboardButton(text="📦 All Orders", callback_data="admin_all_orders"),
        InlineKeyboardButton(text="📊 Statistics", callback_data="admin_stats")
    )
    builder.row(
        InlineKeyboardButton(text="➕ Add Account", callback_data="admin_add_account"),
        InlineKeyboardButton(text="👤 Make Admin", callback_data="admin_make_admin")
    )
    builder.row(
        InlineKeyboardButton(text="🗑️ Remove Product", callback_data="admin_remove_product")
    )
    return builder.as_markup()

async def broadcast_product_notification(product_id: int, name: str, price: float):
    """Broadcast new product notification to all users"""
    users = db.get_all_users()
    product = db.get_product(product_id)
    stock_label = f"{product['stock_quantity']} available" if product else "Available"
    
    message = f"""
🆕 <b>NEW PRODUCT IN STOCK!</b>
━━━━━━━━━━━━━━━━━━━━━━━

✨ <b>{name}</b>
💰 <b>Price:</b> {format_price(price)} USDT
📦 <b>Stock:</b> {stock_label}

⏰ <b>Limited Time Offer</b>
Don't miss out! Stock is limited.
    """
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 BUY NOW", callback_data=f"buy_{product_id}")],
        [InlineKeyboardButton(text="📌 View Details", callback_data=f"product_{product_id}")]
    ])
    
    # send with limited concurrency to avoid flooding and rate limits
    sem = asyncio.Semaphore(10)

    async def _send(u):
        async with sem:
            try:
                image_path = db.get_product_main_image(product)
                if image_path and os.path.exists(image_path):
                    await user_bot.send_photo(
                        chat_id=u['telegram_id'],
                        photo=FSInputFile(image_path),
                        caption=message,
                        reply_markup=keyboard,
                        parse_mode=ParseMode.HTML
                    )
                else:
                    await user_bot.send_message(
                        chat_id=u['telegram_id'],
                        text=message,
                        reply_markup=keyboard,
                        parse_mode=ParseMode.HTML
                    )
            except Exception as e:
                logger.error(f"Failed to send notification to {u['telegram_id']}: {e}")

    tasks = [asyncio.create_task(_send(u)) for u in users]
    await asyncio.gather(*tasks, return_exceptions=True)

# =====================================================
# START & ADMIN PANEL
# =====================================================

@dp.message(Command("start"))
@dp.message(Command("admin"))
async def admin_panel(message: Message):
    """Show admin dashboard"""
    if not is_admin(message.from_user.id):
        await message.answer("⛔ You don't have admin privileges.")
        return
    
    stats = db.get_admin_stats()
    
    dashboard = f"""
🛡️ <b>DNT ELITE — Admin Panel</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Quick Overview</b>
• Users: {stats['total_users']}
• Orders Today: {stats['today_orders']}
• Pending Verifications: {stats['pending_verification']}
• Revenue Today: {format_price(stats['today_revenue'])} USDT
• Total Revenue: {format_price(stats['total_revenue'])} USDT
• Active Products: {stats['total_products']}
• Available Accounts: {stats['available_accounts']}

━━━━━━━━━━━━━━━━━━━━━
<b>Select an action below:</b>
    """
    
    await message.answer(dashboard, reply_markup=create_admin_menu(), parse_mode=ParseMode.HTML)

# =====================================================
# ADD PRODUCT
# =====================================================

@dp.callback_query(F.data == "admin_add_product")
async def admin_add_product(callback: CallbackQuery, state: FSMContext):
    """Start add product flow"""
    if not await check_admin(callback):
        return
    
    await state.clear()
    await state.set_state(AddProduct.name)
    
    await callback.message.edit_text(
        "📝 <b>Add New Product</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━\n\n"
        "<b>Step 1/5:</b> Enter product name\n\n"
        "Example: <i>Slot Ultra Antigravity x20</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data="admin_cancel")]]),
        parse_mode=ParseMode.HTML
    )

@dp.message(AddProduct.name)
async def product_name(message: Message, state: FSMContext):
    """Get product name"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    await state.update_data(name=message.text)
    await state.set_state(AddProduct.description)
    
    await message.answer(
        "📝 <b>Step 2/5:</b> Enter product description\n\n"
        "Example: <i>Premium DNT account with full warranty</i>",
        parse_mode=ParseMode.HTML
    )

@dp.message(AddProduct.description)
async def product_description(message: Message, state: FSMContext):
    """Get product description"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    await state.update_data(description=message.text)
    await state.set_state(AddProduct.price)
    
    await message.answer(
        "💰 <b>Step 3/5:</b> Enter price in USDT\n\n"
        "Example: <i>45.00</i>",
        parse_mode=ParseMode.HTML
    )

@dp.message(AddProduct.price)
async def product_price(message: Message, state: FSMContext):
    """Get product price"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    try:
        price = float(message.text.replace(',', ''))
        if price <= 0:
            raise ValueError("Price must be positive")
        
        await state.update_data(price=price)
        await state.set_state(AddProduct.stock)
        
        await message.answer(
            "📦 <b>Step 4/5:</b> Enter stock quantity\n\n"
            "Example: <i>10</i>",
            parse_mode=ParseMode.HTML
        )
    except:
        await message.answer(
            "❌ Invalid price! Enter a valid number.\n\n"
            "Example: <i>45.00</i>",
            parse_mode=ParseMode.HTML
        )

@dp.message(AddProduct.stock)
async def product_stock(message: Message, state: FSMContext):
    """Get stock quantity"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    try:
        stock = int(message.text)
        if stock < 0:
            raise ValueError("Stock must be positive")
        
        await state.update_data(stock=stock)
        await state.set_state(AddProduct.warranty)
        
        await message.answer(
            "🛡️ <b>Step 5/5:</b> Enter warranty information\n\n"
            "Example: <i>30 days full warranty</i>",
            parse_mode=ParseMode.HTML
        )
    except:
        await message.answer(
            "❌ Invalid stock! Enter a valid number.\n\n"
            "Example: <i>10</i>",
            parse_mode=ParseMode.HTML
        )

@dp.message(AddProduct.warranty)
async def product_warranty(message: Message, state: FSMContext):
    """Get warranty info and confirm"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    data = await state.get_data()
    await state.update_data(warranty=message.text)
    data['warranty'] = message.text
    await state.set_state(AddProduct.image)
    
    await message.answer(
        "🖼️ <b>Step 6/6:</b> Send the product image now.\n\n"
        "Please upload a clear image of the product for users to see.",
        parse_mode=ParseMode.HTML
    )

@dp.message(AddProduct.image)
async def product_image(message: Message, state: FSMContext):
    """Receive product image and confirm product creation"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    if not message.photo:
        await message.answer("❌ Please send a valid product photo.")
        return
    
    data = await state.get_data()
    file_info = await bot.get_file(message.photo[-1].file_id)
    image_filename = f"product_{int(datetime.now().timestamp())}_{secrets.token_hex(3)}.jpg"
    image_path = os.path.join(PRODUCT_IMAGES_DIR, image_filename)
    await bot.download_file(file_info.file_path, image_path)
    await state.update_data(image_path=image_path)
    
    data['image_path'] = image_path
    confirm_text = f"""
✅ <b>Confirm Product Details</b>
━━━━━━━━━━━━━━━━━━━━━

<b>📌 Name:</b> {data['name']}
<b>📝 Description:</b> {data['description']}
<b>💰 Price:</b> {format_price(data['price'])} USDT
<b>📦 Stock:</b> {data['stock']}
<b>🛡️ Warranty:</b> {data['warranty']}
<b>🖼️ Image:</b> Attached

━━━━━━━━━━━━━━━━━━━━━
Click Upload to save this product.
    """
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✅ Upload", callback_data="admin_confirm_product"))
    builder.row(InlineKeyboardButton(text="❌ Cancel", callback_data="admin_cancel"))
    
    await message.answer(confirm_text, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "admin_confirm_product")
async def confirm_product(callback: CallbackQuery, state: FSMContext):
    """Confirm and save product"""
    if not await check_admin(callback):
        return
    
    data = await state.get_data()
    
    try:
        product_id = db.add_product(
            name=data['name'],
            description=data['description'],
            price_usdt=data['price'],
            stock=data['stock'],
            warranty=data['warranty'],
            image_path=data.get('image_path')
        )
        
        await state.clear()
        
        success_text = f"""
✅ <b>Product Added Successfully!</b>
━━━━━━━━━━━━━━━━━━━━━

<b>📌 Name:</b> {data['name']}
<b>💰 Price:</b> {format_price(data['price'])} USDT
<b>📦 Stock:</b> {data['stock']}
<b>🆔 Product ID:</b> {product_id}

Product is now live for users!
        """
        
        await callback.message.edit_text(
            success_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
            parse_mode=ParseMode.HTML
        )
        
        # Broadcast to all users
        await broadcast_product_notification(product_id, data['name'], data['price'])
        
    except Exception as e:
        await callback.answer(f"Error: {str(e)}", show_alert=True)

@dp.callback_query(F.data == "admin_cancel")
async def admin_cancel(callback: CallbackQuery, state: FSMContext):
    """Cancel current operation"""
    await state.clear()
    await callback.message.edit_text(
        "❌ Cancelled.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data == "admin_back")
async def admin_back(callback: CallbackQuery, state: FSMContext):
    """Return to admin panel"""
    if not await check_admin(callback):
        return

    await state.clear()
    stats = db.get_admin_stats()
    
    dashboard = f"""
🛡️ <b>DNT ELITE — Admin Panel</b>
━━━━━━━━━━━━━━━━━━━━━

<b>📊 Statistics</b>
• Total Users: {stats['total_users']}
• Today's Orders: {stats['today_orders']}
• Pending Verification: {stats['pending_verification']}
• Total Revenue: {format_price(stats['total_revenue'])} USDT
• Today's Revenue: {format_price(stats['today_revenue'])} USDT
• Total Products: {stats['total_products']}
• Available Accounts: {stats['available_accounts']}

━━━━━━━━━━━━━━━━━━━━━
<b>Select an action:</b>
    """
    
    await callback.message.edit_text(dashboard, reply_markup=create_admin_menu(), parse_mode=ParseMode.HTML)

# =====================================================
# PENDING ORDERS
# =====================================================

@dp.callback_query(F.data == "admin_pending")
async def admin_pending(callback: CallbackQuery):
    """Show pending orders"""
    if not await check_admin(callback):
        return
    
    orders = db.get_pending_orders()
    
    if not orders:
        await callback.message.edit_text(
            "✅ No pending orders!",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
            parse_mode=ParseMode.HTML
        )
        return
    
    message = "📋 <b>Pending Orders (Awaiting Verification)</b>\n" + "━" * 23 + "\n\n"
    
    for order in orders[:10]:
        message += f"🔍 <b>{order['order_number']}</b>\n"
        message += f"👤 @{order['username'] or 'Unknown'}\n"
        message += f"📌 {order['product_name']}\n"
        message += f"💰 {format_price(order['amount'])} USDT\n"
        message += f"⏰ {order['created_at'][:16]}\n"
        message += "━" * 23 + "\n\n"
    
    builder = InlineKeyboardBuilder()
    # Add a row/button for each pending order so admin can click to verify
    for o in orders[:20]:
        label = f"{o['order_number']} — @{o['username'] or 'Unknown'} — {o['product_name']}"
        builder.row(InlineKeyboardButton(text=label, callback_data=f"admin_verify_{o['id']}"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="admin_back"))
    
    await callback.message.edit_text(message, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)


@dp.callback_query(F.data == "admin_remove_product")
async def admin_remove_product_start(callback: CallbackQuery):
    """Start remove product flow: list products for admin to choose to remove"""
    if not await check_admin(callback):
        return

    products = db.get_products(limit=200)
    if not products:
        await callback.answer("No active products found", show_alert=True)
        return

    builder = InlineKeyboardBuilder()
    for p in products:
        builder.row(InlineKeyboardButton(text=f"{p['name']} ({p['stock_quantity']} pcs)", callback_data=f"admin_remove_{p['id']}"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="admin_back"))

    await callback.message.edit_text(
        "Select a product to remove from the user bot:",
        reply_markup=builder.as_markup(),
        parse_mode=ParseMode.HTML
    )


@dp.callback_query(lambda query: bool(re.fullmatch(r"admin_remove_\d+", query.data)))
async def admin_remove_product_confirm(callback: CallbackQuery):
    """Confirm and deactivate the selected product"""
    if not await check_admin(callback):
        return

    try:
        product_id = int(callback.data.split("_")[2])
    except Exception:
        await callback.answer("Invalid product selection", show_alert=True)
        return

    product = db.get_product(product_id)
    if not product:
        await callback.answer("Product not found or already removed", show_alert=True)
        return

    # Ask for confirmation
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✅ Confirm Remove", callback_data=f"admin_remove_confirm_{product_id}"))
    builder.row(InlineKeyboardButton(text="❌ Cancel", callback_data="admin_back"))

    await callback.message.edit_text(
        f"Are you sure you want to remove <b>{product['name']}</b> from the user bot?",
        reply_markup=builder.as_markup(),
        parse_mode=ParseMode.HTML
    )


@dp.callback_query(F.data.startswith("admin_remove_confirm_"))
async def admin_remove_product_execute(callback: CallbackQuery):
    """Execute product deactivation and notify admin"""
    if not await check_admin(callback):
        return

    try:
        product_id = int(callback.data.split("_")[3])
    except Exception:
        await callback.answer("Invalid product id", show_alert=True)
        return

    product = db.get_product(product_id)
    if not product:
        await callback.answer("Product already removed", show_alert=True)
        return

    success = db.deactivate_product(product_id)
    if success:
        await callback.message.edit_text(
            f"✅ Product <b>{product['name']}</b> removed from user bot.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
            parse_mode=ParseMode.HTML
        )
    else:
        await callback.answer("Failed to remove product", show_alert=True)

@dp.callback_query(F.data.startswith("admin_verify_"))
async def admin_verify(callback: CallbackQuery):
    """Verify payment"""
    if not await check_admin(callback):
        return
    
    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)
    
    if not order:
        await callback.answer("Order not found", show_alert=True)
        return
    
    user = db.get_user_by_id(order['user_id'])
    product = db.get_product(order['product_id'])
    screenshot = db.get_screenshot(order_id)
    
    message = f"""
✅ <b>Verify Payment</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Order:</b> {order['order_number']}
<b>User:</b> @{user['username'] if user else 'N/A'}
<b>Product:</b> {product['name'] if product else 'N/A'}
<b>Amount:</b> {format_price(order['amount'])} USDT
<b>Method:</b> {order['payment_method']}
<b>Screenshot:</b> {'✅ Uploaded' if screenshot else '❌ Missing'}
    """
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✅ Approve & Release", callback_data=f"admin_approve_{order_id}"))
    builder.row(InlineKeyboardButton(text="❌ Reject", callback_data=f"admin_reject_{order_id}"))
    if screenshot:
        builder.row(InlineKeyboardButton(text="📸 View Screenshot", callback_data=f"admin_screenshot_{order_id}"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="admin_pending"))
    
    await callback.message.edit_text(message, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data.startswith("admin_approve_"))
async def admin_approve(callback: CallbackQuery, state: FSMContext):
    """Collect credentials from admin before releasing the account"""
    if not await check_admin(callback):
        return
    
    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)
    
    if not order:
        await callback.answer("Order not found", show_alert=True)
        return
    
    product = db.get_product(order['product_id'])
    accounts = db.get_available_accounts(order['product_id'])
    
    account_note = "" if accounts else "\n\n⚠️ No preloaded account was available. Enter credentials to create and release one manually."

    await state.update_data(order_id=order_id)
    await state.set_state(OrderApproval.order_id)

    await callback.message.edit_text(
        f"✅ <b>Approve & Release</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Please send the account credentials for order <b>{order['order_number']}</b> in one of these formats:\n\n"
        f"Email: your@example.com\n"
        f"Password: supersecure\n"
        f"2FA: 123456 (optional)\n\n"
        f"The user will receive credentials only after you send them."
        f"{account_note}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Cancel", callback_data="admin_back")]]),
        parse_mode=ParseMode.HTML
    )

@dp.message(OrderApproval.order_id)
async def admin_enter_credentials(message: Message, state: FSMContext):
    """Receive credentials from admin and release the account"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    data = await state.get_data()
    order_id = data.get('order_id')

    if not order_id:
        await message.answer("❌ Order not found. Please start again.")
        await state.clear()
        return

    order = db.get_order(order_id)
    if not order:
        await message.answer("❌ Order not found. Please start again.")
        await state.clear()
        return

    product = db.get_product(order['product_id'])

    creds = parse_admin_credentials(message.text)
    if not creds['email'] or not creds['password']:
        await message.answer(
            "❌ Invalid credentials format. Please send credentials like:\n"
            "Email: your@example.com\n"
            "Password: yourpassword\n"
            "2FA: 123456 (optional)"
        )
        return

    accounts = db.get_available_accounts(order['product_id'])
    if accounts:
        account = db.assign_account(accounts[0]['id'], order['user_id'])
        if not account:
            await message.answer("❌ Failed to assign account. Try again.")
            await state.clear()
            return

        db.update_account_credentials(
            account['id'],
            email=creds['email'],
            password=creds['password'],
            twofa_code=creds.get('twofa')
        )
    else:
        new_account_id = db.add_account(
            product_id=order['product_id'],
            email=creds['email'],
            password=creds['password'],
            twofa_code=creds.get('twofa')
        )
        account = db.assign_account(new_account_id, order['user_id'])
        if not account:
            await message.answer("❌ Failed to create and assign account. Try again.")
            await state.clear()
            return

    db.update_order_status(
        order_id,
        'delivered',
        verified_at=datetime.now(),
        delivered_at=datetime.now(),
        verified_by=message.from_user.id
    )

    user = db.get_user_by_id(order['user_id'])
    if user:
        db.update_user_stats(user['id'], order['amount'])

        credentials_msg = f"""
✅ <b>ORDER DELIVERED</b>
━━━━━━━━━━━━━━━━━━━━━

📌 <b>Order:</b> {order['order_number']}
📦 <b>Product:</b> {product['name'] if product else 'N/A'}

🔐 <b>Your Account Details</b>
• Email: <code>{creds['email']}</code>
• Password: <code>{creds['password']}</code>
• 2FA Code: <code>{creds.get('twofa') or 'Not Set'}</code>

🛡️ <b>Warranty:</b> 30 days

⚠️ Change the password immediately and keep your account secure.

If you need help, contact support.
        """

        try:
            await user_bot.send_message(
                chat_id=user['telegram_id'],
                text=credentials_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to notify user {user['telegram_id']}: {e}")

    await state.clear()

    await message.answer(
        f"✅ Credentials sent for order {order['order_number']}.\n"
        "The user has been notified and the order is marked as delivered.\n\n"
        "Use the admin panel to continue managing pending orders.",
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(lambda query: bool(re.fullmatch(r"admin_reject_\d+", query.data)))
async def admin_reject(callback: CallbackQuery):
    """Reject payment"""
    if not await check_admin(callback):
        return

    order_id = int(callback.data.split("_")[2])
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Invalid Screenshot", callback_data=f"admin_reject_reason_{order_id}_invalid_screenshot"))
    builder.row(InlineKeyboardButton(text="❌ Amount Mismatch", callback_data=f"admin_reject_reason_{order_id}_amount_mismatch"))
    builder.row(InlineKeyboardButton(text="❌ Wrong Address", callback_data=f"admin_reject_reason_{order_id}_wrong_address"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data=f"admin_verify_{order_id}"))
    
    await callback.message.edit_text(
        "Select rejection reason:",
        reply_markup=builder.as_markup()
    )

@dp.callback_query(F.data.startswith("admin_reject_reason_"))
async def admin_reject_reason(callback: CallbackQuery):
    """Confirm rejection"""
    if not await check_admin(callback):
        return
    
    payload = callback.data.removeprefix("admin_reject_reason_")
    parts = payload.split("_", 1)
    if len(parts) != 2 or not parts[0].isdigit():
        await callback.answer("Invalid rejection data.", show_alert=True)
        return

    order_id = int(parts[0])
    reason = parts[1].replace("_", " ").title()
    
    order = db.get_order(order_id)
    if not order:
        await callback.answer("Order not found", show_alert=True)
        return
    
    user = db.get_user_by_id(order['user_id'])
    
    db.release_product_stock(order['product_id'], 1)
    db.update_order_status(
        order_id,
        'rejected',
        rejection_reason=reason,
        verified_by=callback.from_user.id
    )

    if user:
        product = db.get_product(order['product_id'])
        reject_msg = f"""
❌ <b>Payment Rejected</b>
━━━━━━━━━━━━━━━━━━━━━

📌 Order: {order['order_number']}
📦 Product: {product['name'] if product else 'N/A'}

<b>Reason:</b> {reason}

Please contact support if you need help.
        """
        try:
            await user_bot.send_message(
                chat_id=user['telegram_id'],
                text=reject_msg,
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.error(f"Failed to notify user {user['telegram_id']}: {e}")

    await callback.message.edit_text(
        f"✅ Payment rejected.\n\n"
        f"Reason: {reason}\n"
        f"User has been notified.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_pending")]]),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data.startswith("admin_screenshot_"))
async def admin_view_screenshot(callback: CallbackQuery):
    """View payment screenshot"""
    if not await check_admin(callback):
        return
    
    order_id = int(callback.data.split("_")[2])
    screenshot = db.get_screenshot(order_id)
    
    if not screenshot or not os.path.exists(screenshot['file_path']):
        await callback.answer("Screenshot not found", show_alert=True)
        return
    
    try:
        await callback.message.answer_photo(
            photo=FSInputFile(screenshot['file_path']),
            caption=f"📸 Screenshot for Order #{order_id}"
        )
    except Exception as e:
        await callback.answer(f"Could not load screenshot: {e}", show_alert=True)

# =====================================================
# STATISTICS
# =====================================================

@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    """Show statistics"""
    if not await check_admin(callback):
        return
    
    stats = db.get_admin_stats()
    
    message = f"""
📊 <b>Full Statistics</b>
━━━━━━━━━━━━━━━━━━━━━

<b>👥 Users</b>
• Total Users: {stats['total_users']}

<b>📦 Orders</b>
• Today's Orders: {stats['today_orders']}
• Pending Verification: {stats['pending_verification']}

<b>💰 Revenue</b>
• Total Revenue: {format_price(stats['total_revenue'])} USDT
• Today's Revenue: {format_price(stats['today_revenue'])} USDT

<b>🛍️ Inventory</b>
• Total Products: {stats['total_products']}
• Available Accounts: {stats['available_accounts']}

━━━━━━━━━━━━━━━━━━━━━
Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}
    """
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔄 Refresh", callback_data="admin_stats"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="admin_back"))
    
    await callback.message.edit_text(message, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

# =====================================================
# ADD ACCOUNT
# =====================================================

@dp.callback_query(F.data == "admin_add_account")
async def admin_add_account_start(callback: CallbackQuery, state: FSMContext):
    """Start add account flow"""
    if not await check_admin(callback):
        return
    
    products = db.get_products()
    
    if not products:
        await callback.answer("No products available", show_alert=True)
        return
    
    builder = InlineKeyboardBuilder()
    for product in products:
        builder.row(InlineKeyboardButton(
            text=f"{product['name']} ({product['stock_quantity']} stock)",
            callback_data=f"select_product_{product['id']}"
        ))
    
    await callback.message.edit_text(
        "Select product to add account to:",
        reply_markup=builder.as_markup()
    )

@dp.callback_query(F.data.startswith("select_product_"))
async def select_product(callback: CallbackQuery, state: FSMContext):
    """Select product for account"""
    product_id = int(callback.data.split("_")[2])
    product = db.get_product(product_id)
    
    if not product:
        await callback.answer("Product not found", show_alert=True)
        return
    
    await state.update_data(product_id=product_id)
    await state.set_state(AddAccount.email)
    
    await callback.message.edit_text(
        f"📧 Add account to: <b>{product['name']}</b>\n\n"
        f"Enter email address:",
        parse_mode=ParseMode.HTML
    )

@dp.message(AddAccount.email)
async def account_email(message: Message, state: FSMContext):
    """Get account email"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    await state.update_data(email=message.text)
    await state.set_state(AddAccount.password)
    await message.answer("🔑 Enter password:")

@dp.message(AddAccount.password)
async def account_password(message: Message, state: FSMContext):
    """Get account password"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    await state.update_data(password=message.text)
    await state.set_state(AddAccount.twofa)
    await message.answer("🔐 Enter 2FA code (or type 'skip'):")

@dp.message(AddAccount.twofa)
async def account_twofa(message: Message, state: FSMContext):
    """Get 2FA code"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    twofa = None if message.text.lower() == 'skip' else message.text
    await state.update_data(twofa=twofa)
    await state.set_state(AddAccount.recovery)
    await message.answer("🔑 Enter recovery phrase (or type 'skip'):")

@dp.message(AddAccount.recovery)
async def account_recovery(message: Message, state: FSMContext):
    """Get recovery phrase"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    recovery = None if message.text.lower() == 'skip' else message.text
    await state.update_data(recovery=recovery)
    await state.set_state(AddAccount.notes)
    await message.answer("📝 Additional notes (or type 'skip'):")

@dp.message(AddAccount.notes)
async def account_notes(message: Message, state: FSMContext):
    """Get additional notes and save"""
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    
    data = await state.get_data()
    notes = None if message.text.lower() == 'skip' else message.text
    
    try:
        account_id = db.add_account(
            product_id=data['product_id'],
            email=data['email'],
            password=data['password'],
            twofa_code=data.get('twofa'),
            recovery_phrase=data.get('recovery'),
            additional_notes=notes
        )
        
        await state.clear()
        
        await message.answer(
            f"✅ <b>Account Added!</b>\n\n"
            f"📧 Email: {data['email']}\n"
            f"🆔 ID: {account_id}\n\n"
            f"Account is ready for sale.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        await message.answer(f"❌ Error: {str(e)}")

# =====================================================
# MAKE ADMIN
# =====================================================

@dp.callback_query(F.data == "admin_make_admin")
async def admin_make_admin(callback: CallbackQuery):
    """Show make admin instructions"""
    if not await check_admin(callback):
        return
    
    await callback.message.edit_text(
        "👤 <b>Make User Admin</b>\n\n"
        "Use: <code>/makeadmin [telegram_id]</code>\n\n"
        "Example: <code>/makeadmin 123456789</code>\n\n"
        "Get ID from @userinfobot",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
        parse_mode=ParseMode.HTML
    )

@dp.message(Command("makeadmin"))
async def makeadmin_command(message: Message):
    """Make user admin"""
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Admin only.")
        return
    
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer("Usage: /makeadmin [telegram_id]")
        return
    
    try:
        user_id = int(parts[1])
        user = db.get_user(user_id)
        
        if not user:
            db.create_user(user_id)
        
        db.make_admin(user_id)
        
        await message.answer(f"✅ User {user_id} is now admin!")
    except:
        await message.answer("❌ Invalid user ID!")

# =====================================================
# ALL ORDERS
# =====================================================

@dp.callback_query(F.data == "admin_all_orders")
async def admin_all_orders(callback: CallbackQuery):
    """Show all orders"""
    if not await check_admin(callback):
        return
    
    orders = db.get_pending_orders()  # Can be extended to show all
    
    if not orders:
        await callback.message.edit_text(
            "📦 No orders",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
            parse_mode=ParseMode.HTML
        )
        return
    
    message = "📦 <b>Recent Orders</b>\n" + "━" * 23 + "\n\n"
    
    for order in orders[:15]:
        message += f"🔍 {order['order_number']}\n"
        message += f"👤 @{order['username'] or 'Unknown'}\n"
        message += f"📌 {order['product_name']}\n"
        message += f"💰 {format_price(order['amount'])} USDT\n"
        message += f"📊 {order['status'].replace('_', ' ').title()}\n"
        message += "━" * 23 + "\n\n"
    
    await callback.message.edit_text(
        message,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 Back", callback_data="admin_back")]]),
        parse_mode=ParseMode.HTML
    )

# =====================================================
# ERROR HANDLER
# =====================================================

async def error_handler(update: types.Update, exception: Exception = None):
    logger.error(f"Error: {exception}", exc_info=True)
    return True

dp.errors.register(error_handler)

# =====================================================
# MAIN
# =====================================================

async def main():
    logger.info("🚀 Starting DNT Elite Admin Bot...")
    logger.info(f"👤 Admin IDs: {ADMIN_IDS}")
    
    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Bot stopped: {e}")
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())

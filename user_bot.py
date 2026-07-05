"""
DNT ELITE — USER BOT
Customer-facing bot for browsing products, placing orders, and uploading payment screenshots
"""

import asyncio
import logging
import os
from datetime import datetime
from typing import Dict, Optional

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton, Message, CallbackQuery, FSInputFile, InputMediaPhoto
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode

from config import USER_BOT_TOKEN, ADMIN_BOT_TOKEN, USDT_ADDRESS, BINANCE_ID, BYBIT_ID, SCREENSHOTS_DIR, ADMIN_IDS
from database import Database

# =====================================================
# SETUP
# =====================================================

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

db = Database()
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

storage = MemoryStorage()
bot = Bot(token=USER_BOT_TOKEN)
admin_notifier = Bot(token=ADMIN_BOT_TOKEN)
dp = Dispatcher(storage=storage)

# =====================================================
# STATE MACHINE
# =====================================================

class OrderState(StatesGroup):
    waiting_for_screenshot = State()

# =====================================================
# HELPER FUNCTIONS
# =====================================================

def format_price(amount: float) -> str:
    return f"${amount:,.2f}"

def create_main_menu() -> InlineKeyboardMarkup:
    """Main menu keyboard"""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🛍️ View Products", callback_data="view_products"))
    builder.row(InlineKeyboardButton(text="📦 My Orders", callback_data="my_orders"))
    builder.row(InlineKeyboardButton(text="💬 How It Works", callback_data="how_it_works"))
    builder.row(InlineKeyboardButton(text="❓ Support", callback_data="support"))
    builder.row(InlineKeyboardButton(text="👤 My Profile", callback_data="my_profile"))
    return builder.as_markup()

def create_product_list_keyboard(products) -> InlineKeyboardMarkup:
    """Create keyboard for product list"""
    builder = InlineKeyboardBuilder()
    for product in products:
        stock_label = f"{product['stock_quantity']} pcs" if product['stock_quantity'] > 0 else "Out"
        builder.row(InlineKeyboardButton(
            text=f"{product['name']} — {format_price(product['price_usdt'])} ({stock_label})",
            callback_data=f"product_{product['id']}"
        ))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="back_main"))
    return builder.as_markup()

def create_payment_method_keyboard(product_id: int) -> InlineKeyboardMarkup:
    """Payment method selection"""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💰 USDT (BEP20)", callback_data=f"pay_usdt_{product_id}"))
    builder.row(InlineKeyboardButton(text="🟡 Binance ID", callback_data=f"pay_binance_{product_id}"))
    builder.row(InlineKeyboardButton(text="🔵 Bybit ID", callback_data=f"pay_bybit_{product_id}"))
    builder.row(InlineKeyboardButton(text="❌ Cancel", callback_data="back_main"))
    return builder.as_markup()


def create_order_action_keyboard(order: dict) -> InlineKeyboardMarkup:
    """Create action buttons for an order based on status."""
    builder = InlineKeyboardBuilder()
    status = order.get('status')

    if status == 'pending_payment':
        builder.row(InlineKeyboardButton(text="📸 Upload Screenshot", callback_data=f"upload_{order['id']}"))
        builder.row(InlineKeyboardButton(text="🔄 Check Status", callback_data=f"check_order_{order['id']}"))
    elif status == 'pending_verification':
        builder.row(InlineKeyboardButton(text="🔄 Check Status", callback_data=f"check_order_{order['id']}"))
    elif status == 'delivered':
        builder.row(InlineKeyboardButton(text="✅ Delivered", callback_data="noop"))
    elif status == 'rejected':
        builder.row(InlineKeyboardButton(text="❌ Rejected", callback_data="noop"))
    else:
        builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="back_main"))

    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="back_main"))
    return builder.as_markup()

# =====================================================
# START & MAIN MENU
# =====================================================

@dp.message(Command("start"))
async def start(message: Message):
    """Start command - greet user"""
    user_id = message.from_user.id
    username = message.from_user.username or "User"
    full_name = message.from_user.full_name or username
    
    # Create user in database
    db.create_user(user_id, username, full_name)
    
    welcome_text = f"""
╔══════════════════════════════════╗
║   🏆 DNT ELITE SHOP 🏆          ║
║  Premium DNT Accounts Online    ║
╚══════════════════════════════════╝

👋 <b>Welcome {full_name}!</b>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✨ <b>Why Choose DNT Elite?</b>

✅ <b>Premium Quality</b>
   High-grade verified DNT accounts

✅ <b>Secure Payments</b>
   USDT • Binance ID • Bybit ID

✅ <b>Expert Verification</b>
   Manual review for each transaction

✅ <b>30-Day Warranty</b>
   Full replacement guarantee

✅ <b>Fast Delivery</b>
   Credentials sent within minutes

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🚀 Let's get started! Select an option below:
    """
    
    await message.answer(welcome_text, reply_markup=create_main_menu(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "back_main")
async def back_to_main(callback: CallbackQuery):
    """Return to main menu"""
    await callback.message.edit_text(
        "🏆 <b>DNT Elite Shop</b>\n\nWelcome back! Ready to continue browsing or check your orders?",
        reply_markup=create_main_menu(),
        parse_mode=ParseMode.HTML
    )

# =====================================================
# VIEW PRODUCTS
# =====================================================

@dp.callback_query(F.data == "view_products")
async def view_products(callback: CallbackQuery):
    """Show all products"""
    products = db.get_products()
    
    if not products:
        no_products = """
╔═══════════════════════════════╗
║   📭 NOT IN STOCK            ║
╚═══════════════════════════════╝

❌ <b>No Products Available</b>

Currently, our inventory is empty.

⏰ <b>Coming Soon!</b>

Admin is preparing new inventory.
Products will be notified automatically.

💬 <i>Follow us for updates and new arrivals!</i>
        """
        await callback.message.edit_text(
            no_products,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Refresh", callback_data="view_products")],
                [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
            ]),
            parse_mode=ParseMode.HTML
        )
        return
    
    message = f"""
╔═══════════════════════════════╗
║  🛍️ AVAILABLE PRODUCTS      ║
╚═══════════════════════════════╝

📦 <b>Total Items:</b> {len(products)}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Select a product from the buttons below to view details and purchase.
"""
    
    await callback.message.edit_text(
        message,
        reply_markup=create_product_list_keyboard(products),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data.startswith("product_"))
async def product_details(callback: CallbackQuery):
    """Show product details"""
    product_id = int(callback.data.split("_")[1])
    product = db.get_product(product_id)
    
    if not product:
        await callback.answer("Product not found", show_alert=True)
        return
    
    stock_status = "🟢 In Stock" if product['stock_quantity'] > 5 else "🟡 Low Stock" if product['stock_quantity'] > 0 else "🔴 Out of Stock"
    
    message = f"""
📦 <b>{product['name']}</b>
━━━━━━━━━━━━━━━━━━━━━

📝 <b>Description:</b>
{product.get('description') or 'Premium DNT account'}

💰 <b>Price:</b> {format_price(product['price_usdt'])} USDT
📦 <b>Stock:</b> {stock_status} ({product['stock_quantity']} available)
🛡️ <b>Warranty:</b> {product.get('warranty') or '30 Days'}

✨ <b>Features:</b>
{product.get('features') or 'Premium Account'}

━━━━━━━━━━━━━━━━━━━━━
Click "Shop It" below to purchase this account.
    """
    
    builder = InlineKeyboardBuilder()
    if product['stock_quantity'] > 0:
        builder.row(InlineKeyboardButton(text="🛒 Shop It", callback_data=f"shop_{product_id}"))
    else:
        builder.row(InlineKeyboardButton(text="❌ Out of Stock", callback_data="noop"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="view_products"))

    image_path = db.get_product_main_image(product)
    if image_path:
        if os.path.exists(image_path):
            await callback.message.answer_photo(
                photo=FSInputFile(image_path),
                caption=message,
                reply_markup=builder.as_markup(),
                parse_mode=ParseMode.HTML
            )
            return
        if isinstance(image_path, str) and image_path.lower().startswith("http"):
            await callback.message.answer_photo(
                photo=image_path,
                caption=message,
                reply_markup=builder.as_markup(),
                parse_mode=ParseMode.HTML
            )
            return

    await callback.message.edit_text(message, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

# =====================================================
# SHOPPING & PAYMENT
# =====================================================

@dp.callback_query(F.data.startswith("buy_"))
async def buy_from_notification(callback: CallbackQuery):
    """Buy product from notification"""
    product_id = int(callback.data.split("_")[1])
    product = db.get_product(product_id)
    
    if not product or product['stock_quantity'] <= 0:
        await callback.answer("❌ Product currently unavailable. Please choose another item.", show_alert=True)
        return
    
    message = f"""
🛒 <b>Purchase: {product['name']}</b>
━━━━━━━━━━━━━━━━━━━━━

<b>💰 Price:</b> {format_price(product['price_usdt'])} USDT
<b>📦 In Stock:</b> {product['stock_quantity']} available
<b>🛡️ Warranty:</b> {product.get('warranty') or '30 Days'}

<b>💳 Select Payment Method:</b>

• <b>USDT (BEP20)</b> — Crypto wallet
• <b>Binance ID</b> — Exchange transfer  
• <b>Bybit ID</b> — Exchange transfer

<i>All payments manually verified for security.</i>
    """
    
    await callback.message.edit_text(
        message,
        reply_markup=create_payment_method_keyboard(product_id),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data.startswith("shop_"))
async def shop_product(callback: CallbackQuery):
    """Select payment method"""
    product_id = int(callback.data.split("_")[1])
    product = db.get_product(product_id)
    
    if not product or product['stock_quantity'] <= 0:
        await callback.answer("❌ Product currently unavailable. Please choose another item.", show_alert=True)
        return
    
    message = f"""
🛒 <b>Purchase: {product['name']}</b>
━━━━━━━━━━━━━━━━━━━━━

<b>💰 Price:</b> {format_price(product['price_usdt'])} USDT
<b>📦 In Stock:</b> {product['stock_quantity']} available
<b>🛡️ Warranty:</b> {product.get('warranty') or '30 Days'}

<b>💳 Select Payment Method:</b>

• <b>USDT (BEP20)</b> — Crypto wallet
• <b>Binance ID</b> — Exchange transfer
• <b>Bybit ID</b> — Exchange transfer

<i>All payments manually verified for security.</i>
    """
    
    await callback.message.edit_text(
        message,
        reply_markup=create_payment_method_keyboard(product_id),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data.startswith("pay_"))
async def payment_instructions(callback: CallbackQuery, state: FSMContext):
    """Show payment instructions"""
    parts = callback.data.split("_")
    payment_type = parts[1]
    product_id = int(parts[2])
    
    product = db.get_product(product_id)
    if not product:
        await callback.answer("Product not found", show_alert=True)
        return
    
    user = db.get_user(callback.from_user.id)
    if not user:
        await callback.answer("User not found", show_alert=True)
        return
    
    # Prevent purchases for unavailable stock
    if product['stock_quantity'] <= 0:
        await callback.answer("❌ Product currently unavailable. Please choose another item.", show_alert=True)
        return

    # Create order
    order = db.create_order(user['id'], product_id, payment_type.upper())
    if not order:
        await callback.answer("Failed to create order", show_alert=True)
        return

    # Get payment address
    payment_methods = {
        'usdt': ('💰 USDT (BEP20)', USDT_ADDRESS),
        'binance': ('🟡 Binance ID', BINANCE_ID),
        'bybit': ('🔵 Bybit ID', BYBIT_ID)
    }
    
    method_name, address = payment_methods.get(payment_type, ('Unknown', ''))
    
    message = f"""
╔══════════════════════════════════╗
║   💳 PAYMENT INSTRUCTIONS       ║
╚══════════════════════════════════╝

📋 <b>Order Details:</b>
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔑 Order ID: <code>{order['order_number']}</code>
📦 Product: <b>{product['name']}</b>
💰 Amount: <b>{format_price(order['amount'])} USDT</b>
🔗 Method: {method_name}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📤 <b>SEND PAYMENT HERE:</b>

<code>{address}</code>

📋 Copy the address above and send payment.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⏳ <b>Time Limit: 30 minutes</b>

After this time, the order will expire.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ <b>Next Steps:</b>

1️⃣ Send exact amount to the address
2️⃣ Take a clear screenshot of the transaction
3️⃣ Return here and upload the screenshot
4️⃣ Our team verifies (5-15 min)
5️⃣ Receive credentials instantly!

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚠️ <b>Important Notes:</b>
• Send exact amount (include network fees)
• Screenshot must clearly show transaction
• Keep your transaction hash/ID
• All payments manually verified

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💬 Questions? Contact support!
    """
    
    await state.update_data(order_id=order['id'])
    await state.set_state(OrderState.waiting_for_screenshot)
    
    await callback.message.edit_text(message, reply_markup=create_order_action_keyboard(order), parse_mode=ParseMode.HTML)

    # No admin notification yet: notify only after screenshot upload.

@dp.callback_query(F.data.startswith("upload_"))
async def upload_screenshot(callback: CallbackQuery, state: FSMContext):
    """Request screenshot upload"""
    order_id = int(callback.data.split("_")[1])
    order = db.get_order(order_id)
    
    if not order:
        await callback.answer("Order not found", show_alert=True)
        return
    
    await state.update_data(order_id=order_id)
    await state.set_state(OrderState.waiting_for_screenshot)
    
    action_text = (
        "📸 <b>Upload Payment Screenshot</b>\n\n"
        "Please send a clear screenshot of your transaction proof.\n"
        "Make sure it includes:\n"
        "• Transaction amount\n"
        "• Recipient address\n"
        "• Transaction ID (if available)\n"
        "• Timestamp\n\n"
        "⚠️ Blurry or invalid screenshots will be rejected."
    )

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔄 Check Status", callback_data=f"check_order_{order_id}"))
    builder.row(InlineKeyboardButton(text="🔙 Back", callback_data="back_main"))

    await callback.message.edit_text(action_text, reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.message(OrderState.waiting_for_screenshot)
async def receive_screenshot(message: Message, state: FSMContext):
    """Receive and save screenshot"""
    if not message.photo:
        await message.answer("❌ Please send a photo/screenshot.")
        return
    
    data = await state.get_data()
    order_id = data.get('order_id')
    
    if not order_id:
        await message.answer("❌ Order not found. Please start over.")
        await state.clear()
        return
    
    order = db.get_order(order_id)
    if not order:
        await message.answer("❌ Order not found.")
        await state.clear()
        return
    
    try:
        # Download photo
        file_info = await bot.get_file(message.photo[-1].file_id)
        file_path = os.path.join(SCREENSHOTS_DIR, f"order_{order_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        
        await bot.download_file(file_info.file_path, file_path)
        
        # Save screenshot record
        db.save_screenshot(order_id, file_path, message.from_user.id)
        
        # Update order status
        db.update_order_status(order_id, 'pending_verification', screenshot_path=file_path)
        
        product = db.get_product(order['product_id'])
        await state.clear()
        
        response = f"""
✅ <b>Screenshot Uploaded Successfully!</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Order:</b> {order['order_number']}
<b>Status:</b> 📸 Awaiting Verification

Our admin team will verify your payment within 5-15 minutes.
You'll be notified when your account is ready!

━━━━━━━━━━━━━━━━━━━━━
<b>Order Status:</b> /orders
        """
        
        await message.answer(response, parse_mode=ParseMode.HTML)
        
        # Notify admins only after screenshot upload, with quick verification actions.
        admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="🔎 Open & Verify", callback_data=f"admin_verify_{order_id}"),
                InlineKeyboardButton(text="📸 View Screenshot", callback_data=f"admin_screenshot_{order_id}")
            ],
            [InlineKeyboardButton(text="✅ Approve & Release", callback_data=f"admin_approve_{order_id}"), InlineKeyboardButton(text="❌ Reject", callback_data=f"admin_reject_{order_id}")]
        ])
        admin_message = f"""
    🔔 <b>NEW PAYMENT TO VERIFY</b>

    Order: {order['order_number']}
    User: @{message.from_user.username or 'Unknown'}
    Product: {product['name']}
    Amount: {format_price(order['amount'])} USDT
    Method: {order['payment_method']}

    Tap "Open & Verify" to jump to the pending order and start verification.
    """
        
        for admin_id in ADMIN_IDS:
            try:
                await admin_notifier.send_message(admin_id, admin_message, parse_mode=ParseMode.HTML, reply_markup=admin_keyboard)
            except Exception as e:
                logger.error(f"Could not notify admin {admin_id}: {e}")
        
    except Exception as e:
        logger.error(f"Error saving screenshot: {e}")
        await message.answer(f"❌ Error uploading screenshot: {str(e)}")

# =====================================================
# MY ORDERS
# =====================================================

@dp.callback_query(F.data == "my_orders")
async def my_orders(callback: CallbackQuery):
    """Show user's orders"""
    user = db.get_user(callback.from_user.id)
    if not user:
        await callback.answer("User not found", show_alert=True)
        return
    
    orders = db.get_user_orders(user['id'])
    
    if not orders:
        await callback.message.edit_text(
            "📦 <b>No Orders Yet</b>\n\nStart shopping to see your orders here!",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🛍️ View Products", callback_data="view_products")],
                [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
            ]),
            parse_mode=ParseMode.HTML
        )
        return
    
    message = "📦 <b>My Orders</b>\n" + "━" * 23 + "\n\n"
    
    status_emoji = {
        'pending_payment': '⏳',
        'pending_verification': '📸',
        'verified': '✅',
        'delivered': '✅',
        'rejected': '❌'
    }
    
    for order in orders:
        emoji = status_emoji.get(order['status'], '📌')
        message += f"{emoji} <b>{order['order_number']}</b>\n"
        message += f"📌 {order['product_name']}\n"
        message += f"💰 {format_price(order['amount'])} USDT\n"
        message += f"📊 {order['status'].replace('_', ' ').title()}\n"
        message += "━" * 23 + "\n\n"
    
    await callback.message.edit_text(
        message,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
        ]),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data.startswith("check_order_"))
async def check_order_status(callback: CallbackQuery):
    """Check specific order status"""
    order_id = int(callback.data.split("_")[2])
    order = db.get_order(order_id)
    
    if not order:
        await callback.answer("Order not found", show_alert=True)
        return
    
    status_text = {
        'pending_payment': '⏳ Waiting for payment',
        'pending_verification': '📸 Awaiting admin verification',
        'verified': '✅ Payment verified',
        'delivered': '✅ Account delivered',
        'rejected': '❌ Payment rejected'
    }

    caption = f"""
📋 <b>Order Status</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Order Number:</b> {order['order_number']}
<b>Status:</b> {status_text.get(order['status'], order['status'])}
<b>Amount:</b> {format_price(order['amount'])} USDT
<b>Payment Method:</b> {order['payment_method']}
<b>Created:</b> {order['created_at'][:16]}
"""

    if order['status'] == 'rejected' and order.get('rejection_reason'):
        caption += f"\n<b>Rejection Reason:</b> {order['rejection_reason']}\n"

    caption += "\nKeep this order number for any follow-up."

    await callback.message.answer(caption, reply_markup=create_order_action_keyboard(order), parse_mode=ParseMode.HTML)

# =====================================================
# INFO PAGES
# =====================================================

@dp.callback_query(F.data == "how_it_works")
async def how_it_works(callback: CallbackQuery):
    """Show how it works"""
    message = """
💬 <b>How It Works</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Step 1: Browse Products</b>
• Click "View Products"
• See all available DNT accounts
• Check price, stock, and warranty

<b>Step 2: Purchase</b>
• Click "Shop It" on any product
• Select payment method
• Note the payment address

<b>Step 3: Send Payment</b>
• Send USDT to the provided address
• Include transaction ID if possible
• Send from verified account

<b>Step 4: Upload Proof</b>
• Take screenshot of transaction
• Upload via "Upload Screenshot"
• Include amount and recipient address

<b>Step 5: Verification</b>
• Admin verifies payment (5-15 min)
• You receive notification
• Account credentials sent automatically

<b>Step 6: Access Account</b>
• Login with provided credentials
• Change password immediately
• Enable your own 2FA security

━━━━━━━━━━━━━━━━━━━━━
Questions? Click "Support" for help!
    """
    
    await callback.message.edit_text(
        message,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
        ]),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data == "support")
async def support(callback: CallbackQuery):
    """Show support info"""
    message = """
❓ <b>Support & FAQ</b>
━━━━━━━━━━━━━━━━━━━━━

<b>How long does verification take?</b>
• Usually 5-15 minutes during business hours.

<b>What if my payment is rejected?</b>
• You will receive a clear rejection reason.
• Re-upload the screenshot after fixing the issue.

<b>Can I get a refund?</b>
• Once delivered, refunds are not available.
• Warranty still applies for account issues.

<b>Is my account secure?</b>
• Yes, every account is manually verified.
• Change your password immediately after delivery.

<b>Payment methods:</b>
• USDT (BEP20)
• Binance ID
• Bybit ID

<b>Need help?</b>
• Contact <code>@Bigbards</code> directly for support.
"""
    
    await callback.message.edit_text(
        message,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Contact @Bigbards", url="https://t.me/Bigbards")],
            [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
        ]),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data == "my_profile")
async def my_profile(callback: CallbackQuery):
    """Show user profile"""
    user = db.get_user(callback.from_user.id)
    
    if not user:
        await callback.answer("User not found", show_alert=True)
        return
    
    message = f"""
👤 <b>My Profile</b>
━━━━━━━━━━━━━━━━━━━━━

<b>Username:</b> @{user['username'] or 'N/A'}
<b>Name:</b> {user['full_name'] or 'N/A'}
<b>Join Date:</b> {user['join_date'][:10]}

<b>📊 Statistics:</b>
• Total Orders: {user['total_orders']}
• Total Spent: {format_price(user['total_spent'])} USDT
• Trust Score: {user['trust_score']}/100
    """
    
    await callback.message.edit_text(
        message,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back", callback_data="back_main")]
        ]),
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
    logger.info("🚀 Starting DNT Elite User Bot...")
    logger.info(f"📁 Database: dnt_bot.db")
    logger.info(f"📁 Screenshots: {SCREENSHOTS_DIR}")
    
    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Bot stopped: {e}")
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())

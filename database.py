"""
DNT ELITE — Database Module
Handles all database operations for users, products, orders, and accounts
"""

import sqlite3
import os
import secrets
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from config import DATABASE_FILE


class Database:
    """SQLite database handler for DNT Elite system"""
    
    def __init__(self, db_file: str = DATABASE_FILE):
        self.db_file = db_file
        self._init_database()
        self.product_image_column = self._get_product_image_column()
    
    def _get_connection(self):
        """Get database connection with row factory"""
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        return conn
    
    def _get_product_image_column(self) -> Optional[str]:
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(products)")
        columns = [column[1] for column in cursor.fetchall()]
        conn.close()
        if 'images' in columns:
            return 'images'
        if 'image_path' in columns:
            return 'image_path'
        return None
    
    def _init_database(self):
        """Initialize all tables"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Users table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER UNIQUE NOT NULL,
                username TEXT,
                full_name TEXT,
                join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                total_orders INTEGER DEFAULT 0,
                total_spent REAL DEFAULT 0,
                trust_score INTEGER DEFAULT 100,
                is_admin INTEGER DEFAULT 0,
                referral_code TEXT UNIQUE,
                banned INTEGER DEFAULT 0
            )
        """)
        
        # Products table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                price_usdt REAL NOT NULL,
                category TEXT DEFAULT 'General',
                stock_quantity INTEGER DEFAULT 0,
                warranty TEXT,
                features TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Orders table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                currency TEXT DEFAULT 'USDT',
                status TEXT DEFAULT 'pending_payment',
                payment_method TEXT,
                crypto_address TEXT,
                screenshot_path TEXT,
                tx_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                paid_at TIMESTAMP,
                verified_at TIMESTAMP,
                verified_by INTEGER,
                delivered_at TIMESTAMP,
                rejection_reason TEXT,
                expires_at TIMESTAMP,
                admin_notes TEXT
            )
        """)
        
        # Accounts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                email TEXT NOT NULL,
                password TEXT NOT NULL,
                twofa_code TEXT,
                recovery_phrase TEXT,
                additional_notes TEXT,
                status TEXT DEFAULT 'available',
                sold_to_user_id INTEGER,
                sold_at TIMESTAMP,
                warranty_expires TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Screenshots table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS screenshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                uploaded_by INTEGER NOT NULL,
                verified_by INTEGER,
                verified_at TIMESTAMP
            )
        """)
        
        # Create indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_telegram ON users(telegram_id)")
        
        # =====================================================
        # MIGRATION: Add missing columns to existing tables
        # =====================================================
        
        # Check if warranty column exists in products table
        cursor.execute("PRAGMA table_info(products)")
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'warranty' not in columns:
            cursor.execute("ALTER TABLE products ADD COLUMN warranty TEXT")
        
        if 'category' not in columns:
            cursor.execute("ALTER TABLE products ADD COLUMN category TEXT DEFAULT 'General'")
        
        if 'features' not in columns:
            cursor.execute("ALTER TABLE products ADD COLUMN features TEXT")
        if 'images' not in columns:
            cursor.execute("ALTER TABLE products ADD COLUMN images TEXT")
        if 'image_path' not in columns:
            cursor.execute("ALTER TABLE products ADD COLUMN image_path TEXT")
        
        # Check if product_name column exists in orders table (for joins)
        cursor.execute("PRAGMA table_info(orders)")
        order_columns = [column[1] for column in cursor.fetchall()]
        
        if 'product_name' not in order_columns:
            # This is a view column, not needed in migration
            pass
        
        conn.commit()
        conn.close()
    
    # =====================================================
    # USER OPERATIONS
    # =====================================================
    
    def create_user(self, telegram_id: int, username: str = None, full_name: str = None) -> int:
        """Create new user or return existing user ID"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id FROM users WHERE telegram_id = ?", (telegram_id,))
        existing = cursor.fetchone()
        
        if existing:
            conn.close()
            return existing[0]
        
        referral_code = f"DNT-{telegram_id}-{secrets.token_hex(4)}".upper()
        
        cursor.execute("""
            INSERT INTO users (telegram_id, username, full_name, referral_code)
            VALUES (?, ?, ?, ?)
        """, (telegram_id, username, full_name, referral_code))
        
        conn.commit()
        user_id = cursor.lastrowid
        conn.close()
        return user_id
    
    def get_user(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        """Get user by telegram ID"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))
        user = cursor.fetchone()
        conn.close()
        return dict(user) if user else None

    def get_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get user by internal user ID"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        conn.close()
        return dict(user) if user else None
    
    def get_product_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        """Get existing product by normalized name"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM products WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND is_active = 1",
            (name,)
        )
        product = cursor.fetchone()
        conn.close()
        return dict(product) if product else None

    def get_product_ids_by_name(self, name: str) -> List[int]:
        """Return all active product IDs matching a normalized product name"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM products WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND is_active = 1",
            (name,)
        )
        ids = [row[0] for row in cursor.fetchall()]
        conn.close()
        return ids
    
    def get_all_users(self) -> List[Dict[str, Any]]:
        """Get all non-banned users"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE banned = 0")
        users = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return users
    
    def is_admin(self, telegram_id: int) -> bool:
        """Check if user is admin"""
        user = self.get_user(telegram_id)
        return bool(user.get('is_admin', 0)) if user else False
    
    def make_admin(self, telegram_id: int) -> None:
        """Grant admin status to user"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_admin = 1 WHERE telegram_id = ?", (telegram_id,))
        conn.commit()
        conn.close()
    
    def update_user_stats(self, user_id: int, amount: float) -> None:
        """Update user order count and total spent"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE users 
            SET total_orders = total_orders + 1, total_spent = total_spent + ?
            WHERE id = ?
        """, (amount, user_id))
        conn.commit()
        conn.close()
    
    # =====================================================
    # PRODUCT OPERATIONS
    # =====================================================
    
    def add_product(self, name: str, description: str, price_usdt: float, 
                    stock: int, warranty: str, image_path: str = None) -> int:
        """Add a new product or update an existing matching product"""
        existing = self.get_product_by_name(name)
        image_column = self.product_image_column or 'images'
        image_value = None

        if image_path:
            if image_column == 'image_path':
                image_value = image_path
            else:
                image_value = json.dumps([image_path])

        conn = self._get_connection()
        cursor = conn.cursor()

        if existing:
            if image_column == 'image_path':
                cursor.execute("""
                    UPDATE products
                    SET description = ?,
                        price_usdt = ?,
                        stock_quantity = stock_quantity + ?,
                        warranty = ?,
                        image_path = COALESCE(?, image_path),
                        category = ?,
                        features = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (description, price_usdt, stock, warranty, image_value, "General", "Premium Account", existing['id']))
            else:
                cursor.execute("""
                    UPDATE products
                    SET description = ?,
                        price_usdt = ?,
                        stock_quantity = stock_quantity + ?,
                        warranty = ?,
                        images = COALESCE(?, images),
                        category = ?,
                        features = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (description, price_usdt, stock, warranty, image_value, "General", "Premium Account", existing['id']))
            conn.commit()
            conn.close()
            return existing['id']

        if image_column == 'image_path':
            cursor.execute("""
                INSERT INTO products (name, description, price_usdt, stock_quantity, warranty, image_path, category, features)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, description, price_usdt, stock, warranty, image_value, "General", "Premium Account"))
        else:
            cursor.execute("""
                INSERT INTO products (name, description, price_usdt, stock_quantity, warranty, images, category, features)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (name, description, price_usdt, stock, warranty, image_value, "General", "Premium Account"))
        
        conn.commit()
        product_id = cursor.lastrowid
        conn.close()
        return product_id
    
    def get_products(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get all active products and merge duplicate names by stock"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM products WHERE is_active = 1 ORDER BY id DESC LIMIT ?
        """, (limit,))
        rows = [dict(row) for row in cursor.fetchall()]
        conn.close()

        merged = {}
        for product in rows:
            key = product['name'].strip().lower()
            quantity = int(product.get('stock_quantity', 0) or 0)
            if key not in merged:
                merged[key] = product.copy()
                merged[key]['stock_quantity'] = quantity
                merged[key]['_row_stock'] = quantity
            else:
                existing = merged[key]
                existing['stock_quantity'] += quantity
                if quantity > 0 and existing.get('_row_stock', 0) <= 0:
                    existing.update(product)
                    existing['_row_stock'] = quantity
                elif product['id'] > existing['id'] and quantity > 0:
                    existing.update(product)
                    existing['_row_stock'] = quantity
        products = []
        for product in merged.values():
            if int(product.get('stock_quantity', 0) or 0) <= 0:
                continue
            product.pop('_row_stock', None)
            products.append(product)
        return products

    def get_product(self, product_id: int) -> Optional[Dict[str, Any]]:
        """Get product by ID"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM products WHERE id = ? AND is_active = 1", (product_id,))
        product = cursor.fetchone()
        conn.close()
        return dict(product) if product else None

    def get_product_images(self, product: Dict[str, Any]) -> List[str]:
        """Return a list of image URLs or local file paths for a product."""
        if not product:
            return []
        image_column = self.product_image_column or 'images'
        if image_column == 'image_path':
            image_path = product.get('image_path')
            return [image_path] if image_path else []

        images_data = product.get('images')
        if not images_data:
            return []

        if isinstance(images_data, str):
            try:
                parsed = json.loads(images_data)
            except json.JSONDecodeError:
                parsed = images_data
        else:
            parsed = images_data

        if isinstance(parsed, list):
            return [str(item) for item in parsed if item]
        if isinstance(parsed, str):
            return [parsed]

        # Fallback to legacy image_path if images column exists but is empty
        image_path = product.get('image_path')
        return [image_path] if image_path else []

    def get_product_main_image(self, product: Dict[str, Any]) -> Optional[str]:
        """Return the first available product image for display."""
        images = self.get_product_images(product)
        return images[0] if images else None
    
    # =====================================================
    # ORDER OPERATIONS
    # =====================================================
    
    def create_order(self, user_id: int, product_id: int, payment_method: str) -> Optional[Dict[str, Any]]:
        """Create new order and reserve product stock"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        product = self.get_product(product_id)
        if not product or int(product.get('stock_quantity', 0) or 0) <= 0:
            conn.close()
            return None

        cursor.execute(
            "UPDATE products SET stock_quantity = stock_quantity - 1 WHERE id = ? AND stock_quantity > 0",
            (product_id,)
        )
        if cursor.rowcount == 0:
            conn.close()
            return None

        order_number = f"ORD-{datetime.now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"
        expires_at = datetime.now() + timedelta(minutes=30)
        
        try:
            cursor.execute("""
                INSERT INTO orders (order_number, user_id, product_id, amount, payment_method, expires_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (order_number, user_id, product_id, product['price_usdt'], payment_method, expires_at, 'pending_payment'))
            
            conn.commit()
            order_id = cursor.lastrowid
            cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
            order = cursor.fetchone()
            return dict(order) if order else None
        except Exception:
            self.release_product_stock(product_id, 1)
            conn.rollback()
            return None
        finally:
            conn.close()

    def reserve_product_stock(self, product_id: int, quantity: int = 1) -> bool:
        """Reserve stock for a product if enough quantity exists."""
        if quantity <= 0:
            return True

        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE products SET stock_quantity = stock_quantity - ? WHERE id = ? AND stock_quantity >= ?",
            (quantity, product_id, quantity)
        )
        success = cursor.rowcount > 0
        conn.commit()
        conn.close()
        return success

    def release_product_stock(self, product_id: int, quantity: int = 1) -> None:
        """Restore stock when an order is released back to inventory."""
        if quantity <= 0:
            return

        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE products SET stock_quantity = stock_quantity + ? WHERE id = ?",
            (quantity, product_id)
        )
        conn.commit()
        conn.close()
    
    def get_order(self, order_id: int) -> Optional[Dict[str, Any]]:
        """Get order by ID"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cursor.fetchone()
        conn.close()
        return dict(order) if order else None
    
    def get_user_orders(self, user_id: int) -> List[Dict[str, Any]]:
        """Get all orders for user"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT o.*, p.name as product_name
            FROM orders o
            JOIN products p ON o.product_id = p.id
            WHERE o.user_id = ?
            ORDER BY o.created_at DESC
        """, (user_id,))
        orders = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return orders
    
    def get_pending_orders(self) -> List[Dict[str, Any]]:
        """Get all pending verification orders"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT o.*, u.username, p.name as product_name
            FROM orders o
            JOIN users u ON o.user_id = u.id
            JOIN products p ON o.product_id = p.id
            WHERE o.status = 'pending_verification'
            ORDER BY o.created_at ASC
        """)
        orders = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return orders
    
    def update_order_status(self, order_id: int, status: str, **kwargs) -> None:
        """Update order status and additional fields"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        updates = ["status = ?"]
        params = [status]
        
        for key, value in kwargs.items():
            updates.append(f"{key} = ?")
            params.append(value)
        
        params.append(order_id)
        query = f"UPDATE orders SET {', '.join(updates)} WHERE id = ?"
        cursor.execute(query, params)
        conn.commit()
        conn.close()
    
    # =====================================================
    # ACCOUNT OPERATIONS
    # =====================================================
    
    def add_account(self, product_id: int, email: str, password: str, 
                    twofa_code: str = None, recovery_phrase: str = None, 
                    additional_notes: str = None) -> int:
        """Add account to product"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO accounts (product_id, email, password, twofa_code, recovery_phrase, additional_notes)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (product_id, email, password, twofa_code, recovery_phrase, additional_notes))
        
        conn.commit()
        account_id = cursor.lastrowid
        conn.close()
        return account_id
    
    def get_available_accounts(self, product_id: int) -> List[Dict[str, Any]]:
        """Get available accounts for product and duplicate product names"""
        product = self.get_product(product_id)
        if not product:
            return []

        product_ids = self.get_product_ids_by_name(product['name'])
        if not product_ids:
            return []

        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT * FROM accounts WHERE product_id IN ({','.join('?' for _ in product_ids)}) AND status = 'available' ORDER BY id
        """, tuple(product_ids))
        accounts = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return accounts
    
    def assign_account(self, account_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        """Assign account to user"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        warranty_expires = datetime.now() + timedelta(days=30)
        cursor.execute("""
            UPDATE accounts 
            SET status = 'sold', sold_to_user_id = ?, sold_at = CURRENT_TIMESTAMP, warranty_expires = ?
            WHERE id = ?
        """, (user_id, warranty_expires, account_id))
        
        cursor.execute("SELECT * FROM accounts WHERE id = ?", (account_id,))
        account = cursor.fetchone()
        
        conn.commit()
        conn.close()
        
        return dict(account) if account else None

    def update_account_credentials(self, account_id: int, email: str, password: str, twofa_code: str = None) -> None:
        """Save account credentials after admin entry"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE accounts
            SET email = ?, password = ?, twofa_code = ?
            WHERE id = ?
        """, (email, password, twofa_code, account_id))
        conn.commit()
        conn.close()
    
    # =====================================================
    # SCREENSHOT OPERATIONS
    # =====================================================
    
    def save_screenshot(self, order_id: int, file_path: str, uploaded_by: int) -> int:
        """Save screenshot record"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO screenshots (order_id, file_path, uploaded_by)
            VALUES (?, ?, ?)
        """, (order_id, file_path, uploaded_by))
        
        conn.commit()
        screenshot_id = cursor.lastrowid
        conn.close()
        return screenshot_id
    
    def get_screenshot(self, order_id: int) -> Optional[Dict[str, Any]]:
        """Get latest screenshot for order"""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM screenshots WHERE order_id = ? ORDER BY uploaded_at DESC LIMIT 1
        """, (order_id,))
        screenshot = cursor.fetchone()
        conn.close()
        return dict(screenshot) if screenshot else None
    
    # =====================================================
    # STATISTICS
    # =====================================================
    
    def get_admin_stats(self) -> Dict[str, Any]:
        """Get dashboard statistics"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM orders WHERE DATE(created_at) = DATE('now')")
        today_orders = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'pending_verification'")
        pending = cursor.fetchone()[0]
        
        cursor.execute("SELECT SUM(amount) FROM orders WHERE status = 'delivered'")
        total_revenue = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT SUM(amount) FROM orders WHERE status = 'delivered' AND DATE(created_at) = DATE('now')")
        today_revenue = cursor.fetchone()[0] or 0
        
        cursor.execute("SELECT COUNT(*) FROM products WHERE is_active = 1")
        products = cursor.fetchone()[0]
        
        cursor.execute("SELECT COUNT(*) FROM accounts WHERE status = 'available'")
        accounts = cursor.fetchone()[0]
        
        conn.close()
        
        return {
            'total_users': total_users,
            'today_orders': today_orders,
            'pending_verification': pending,
            'total_revenue': float(total_revenue),
            'today_revenue': float(today_revenue),
            'total_products': products,
            'available_accounts': accounts,
        }

    def deactivate_product(self, product_id: int) -> bool:
        """Mark a product as inactive (removed from user bot listing)."""
        conn = self._get_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE products SET is_active = 0 WHERE id = ?", (product_id,))
        success = cursor.rowcount > 0
        conn.commit()
        conn.close()
        return success

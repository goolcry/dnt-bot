# Create a file called fix_admin.py
import sqlite3

# Your admin ID
ADMIN_ID = 7336477309

# Connect to database
conn = sqlite3.connect("dnt_bot.db")
cursor = conn.cursor()

# Check if user exists
cursor.execute("SELECT * FROM users WHERE telegram_id = ?", (ADMIN_ID,))
user = cursor.fetchone()

if user:
    # Update existing user to admin
    cursor.execute("UPDATE users SET is_admin = 1 WHERE telegram_id = ?", (ADMIN_ID,))
    print(f"✅ User {ADMIN_ID} is now admin!")
else:
    # Create user and make admin
    cursor.execute("""
        INSERT INTO users (telegram_id, username, full_name, is_admin, referral_code)
        VALUES (?, ?, ?, ?, ?)
    """, (ADMIN_ID, "admin", "Admin User", 1, "ADMIN-001"))
    print(f"✅ Admin user {ADMIN_ID} created!")

conn.commit()
conn.close()
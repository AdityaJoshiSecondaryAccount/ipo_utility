import pymysql
import sys
import os

# Add parent directory to path to read Django settings
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from userproject.settings import DATABASES

def run_migration():
    db = DATABASES['default']
    print(f"Connecting to database {db['NAME']} on {db['HOST']}...")
    conn = pymysql.connect(
        host=db['HOST'],
        user=db['USER'],
        password=db['PASSWORD'],
        database=db['NAME'],
        port=int(db.get('PORT', 3306)),
        autocommit=True
    )
    cursor = conn.cursor()

    try:
        print("\n--- Step 1: Adding broker_id columns ---")
        for table in ['contacts', 'conversations', 'messages']:
            cursor.execute(f"SHOW COLUMNS FROM `{table}` LIKE 'broker_id'")
            if cursor.fetchone():
                print(f"  [✓] `{table}`.broker_id already exists.")
            else:
                cursor.execute(f"ALTER TABLE `{table}` ADD COLUMN `broker_id` INT NULL AFTER `id`, ADD INDEX `idx_{table}_broker_id` (`broker_id`)")
                print(f"  [+] Added `broker_id` to `{table}`.")

        print("\n--- Step 2: Backfilling broker_id for existing data ---")
        # Backfill conversations from home_groupdetail.user_id (defaulting to 1 for utilityadmin)
        cursor.execute("""
            UPDATE conversations c
            LEFT JOIN home_groupdetail g ON c.group_id = g.id
            SET c.broker_id = COALESCE(g.user_id, 1)
            WHERE c.broker_id IS NULL
        """)
        print(f"  [✓] Updated {cursor.rowcount} conversation records.")

        # Backfill contacts from conversations
        cursor.execute("""
            UPDATE contacts ct
            JOIN conversations cv ON ct.id = cv.contact_id
            SET ct.broker_id = cv.broker_id
            WHERE ct.broker_id IS NULL
        """)
        cursor.execute("UPDATE contacts SET broker_id = 1 WHERE broker_id IS NULL")
        print(f"  [✓] Updated contacts broker_id.")

        # Backfill messages from conversations
        cursor.execute("""
            UPDATE messages m
            JOIN conversations cv ON m.conversation_id = cv.id
            SET m.broker_id = cv.broker_id
            WHERE m.broker_id IS NULL
        """)
        print(f"  [✓] Updated {cursor.rowcount} message records.")

        print("\n--- Step 3: Updating constraints and composite indexes ---")
        # 1. Update contacts index
        cursor.execute("SHOW INDEX FROM contacts WHERE Key_name = 'phone_number'")
        if cursor.fetchone():
            try:
                cursor.execute("ALTER TABLE contacts DROP INDEX `phone_number`")
                print("  [-] Dropped legacy global unique index `phone_number` on `contacts`.")
            except Exception as e:
                print(f"  [!] Note on dropping phone_number: {e}")

        cursor.execute("SHOW INDEX FROM contacts WHERE Key_name = 'unique_broker_contact_phone'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE contacts ADD UNIQUE KEY `unique_broker_contact_phone` (`broker_id`, `phone_number`)")
            print("  [+] Added composite unique key `unique_broker_contact_phone` (broker_id, phone_number).")
        else:
            print("  [✓] `unique_broker_contact_phone` already exists on `contacts`.")

        # 2. Update conversations index
        # MySQL requires an index on contact_id because of FK constraint conversations_contact_id_b6d8cd38_fk_contacts_id
        cursor.execute("SHOW INDEX FROM conversations WHERE Key_name = 'idx_conversations_contact_id'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE conversations ADD INDEX `idx_conversations_contact_id` (`contact_id`)")
            print("  [+] Added supporting index `idx_conversations_contact_id`.")

        cursor.execute("SHOW INDEX FROM conversations WHERE Key_name = 'contact_id'")
        if cursor.fetchone():
            try:
                cursor.execute("ALTER TABLE conversations DROP INDEX `contact_id`")
                print("  [-] Dropped legacy global unique index `contact_id` on `conversations`.")
            except Exception as e:
                print(f"  [!] Note on dropping contact_id index: {e}")

        cursor.execute("SHOW INDEX FROM conversations WHERE Key_name = 'unique_broker_conversation'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE conversations ADD UNIQUE KEY `unique_broker_conversation` (`broker_id`, `contact_id`)")
            print("  [+] Added composite unique key `unique_broker_conversation` (broker_id, contact_id).")
        else:
            print("  [✓] `unique_broker_conversation` already exists on `conversations`.")

        print("\n==========================================")
        print("🎉 Migration completed successfully!")
        print("Each broker can now have an isolated chatbox and contact list.")
        print("==========================================")

    finally:
        cursor.close()
        conn.close()

if __name__ == '__main__':
    run_migration()

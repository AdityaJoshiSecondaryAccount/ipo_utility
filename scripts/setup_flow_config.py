import pymysql
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from userproject.settings import DATABASES

db = DATABASES['default']
conn = pymysql.connect(
    host=db['HOST'],
    user=db['USER'],
    password=db['PASSWORD'],
    database=db['NAME'],
    port=int(db.get('PORT', 3306)),
    autocommit=True
)
cursor = conn.cursor()

create_table_sql = """
CREATE TABLE IF NOT EXISTS `whatsapp_flow_config` (
    `id` INT NOT NULL AUTO_INCREMENT,
    `broker_routing_mode` VARCHAR(30) NOT NULL DEFAULT 'selected_broker',
    `selected_broker_id` BIGINT NULL,
    `allowed_sides` VARCHAR(20) NOT NULL DEFAULT 'BUY',
    `selected_ipo_ids` JSON NULL,
    `pricing_mode` VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    `is_rate_editable` TINYINT(1) NOT NULL DEFAULT 1,
    `fixed_rates` JSON NULL,
    `updated_by` VARCHAR(150) NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""

cursor.execute(create_table_sql)
print("Table `whatsapp_flow_config` created or verified.")

# Find default broker (prefer user id 1 or user associated with 9924029092)
cursor.execute("SELECT id, username FROM home_customuser WHERE is_superuser = 1 ORDER BY id ASC LIMIT 1")
superuser_row = cursor.fetchone()
default_broker_id = superuser_row[0] if superuser_row else 1
default_broker_name = superuser_row[1] if superuser_row else "utilityadmin"

# Check if row 1 exists
cursor.execute("SELECT id, selected_broker_id FROM `whatsapp_flow_config` WHERE id = 1")
row = cursor.fetchone()
if not row:
    cursor.execute("""
        INSERT INTO `whatsapp_flow_config` 
        (id, broker_routing_mode, selected_broker_id, allowed_sides, selected_ipo_ids, pricing_mode, is_rate_editable, fixed_rates, updated_by)
        VALUES (1, 'selected_broker', %s, 'BUY', '[]', 'OPEN', 1, '{}', %s)
    """, (default_broker_id, default_broker_name))
    print(f"Seeded default flow config with broker {default_broker_name} (ID: {default_broker_id}).")
else:
    print(f"Flow config already exists (Selected broker ID: {row[1]}).")

cursor.close()
conn.close()

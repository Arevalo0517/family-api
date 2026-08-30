import os
import psycopg

database_url = os.environ["DATABASE_URL"]

HOUSEHOLD_NAME = os.environ.get("HOUSEHOLD_NAME", "Casa")
MEMBER_NAME = os.environ.get("PRIMARY_MEMBER_NAME", "David")
TELEGRAM_USER_ID = int(os.environ["PRIMARY_TELEGRAM_USER_ID"])

with psycopg.connect(database_url) as conn:
    with conn.cursor() as cur:

        # Buscar o crear household
        cur.execute(
            """
            SELECT id
            FROM households
            WHERE name = %s
            ORDER BY id
            LIMIT 1
            """,
            (HOUSEHOLD_NAME,)
        )

        row = cur.fetchone()

        if row:
            household_id = row[0]
            print(f"Household existente: {household_id}")
        else:
            cur.execute(
                """
                INSERT INTO households (name)
                VALUES (%s)
                RETURNING id
                """,
                (HOUSEHOLD_NAME,)
            )

            household_id = cur.fetchone()[0]
            print(f"Household creado: {household_id}")

        # Crear o actualizar miembro principal
        cur.execute(
            """
            INSERT INTO family_members (
                household_id,
                name,
                telegram_user_id,
                role
            )
            VALUES (%s, %s, %s, 'owner')
            ON CONFLICT (telegram_user_id)
            DO UPDATE SET
                household_id = EXCLUDED.household_id,
                name = EXCLUDED.name,
                role = EXCLUDED.role
            RETURNING id
            """,
            (
                household_id,
                MEMBER_NAME,
                TELEGRAM_USER_ID
            )
        )

        member_id = cur.fetchone()[0]

        # Crear lista de compras principal si no existe
        cur.execute(
            """
            SELECT id
            FROM shopping_lists
            WHERE household_id = %s
              AND name = 'Casa'
            LIMIT 1
            """,
            (household_id,)
        )

        shopping_list = cur.fetchone()

        if not shopping_list:
            cur.execute(
                """
                INSERT INTO shopping_lists (
                    household_id,
                    name
                )
                VALUES (%s, 'Casa')
                """,
                (household_id,)
            )

        conn.commit()

print("")
print("Family AI initialized")
print(f"Household ID: {household_id}")
print(f"Member ID: {member_id}")
print(f"Name: {MEMBER_NAME}")
print(f"Telegram ID: {TELEGRAM_USER_ID}")

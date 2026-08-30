import os
import psycopg

database_url = os.environ["DATABASE_URL"]

with open("schema.sql", "r") as file:
    schema = file.read()

with psycopg.connect(database_url) as conn:
    with conn.cursor() as cur:
        cur.execute(schema)

    conn.commit()

print("Family database initialized successfully.")

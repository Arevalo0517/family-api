import os
import psycopg
from fastapi import FastAPI

app = FastAPI(title="Family API")


@app.get("/")
def root():
    return {
        "service": "Family API",
        "status": "online"
    }


@app.get("/health")
def health():
    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        return {
            "status": "error",
            "database": "DATABASE_URL not configured"
        }

    try:
        with psycopg.connect(database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                result = cur.fetchone()

        return {
            "status": "ok",
            "database": "connected",
            "test": result[0]
        }

    except Exception as e:
        return {
            "status": "error",
            "database": str(e)
        }

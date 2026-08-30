import os
from datetime import date
from decimal import Decimal

import psycopg
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field


app = FastAPI(title="Family API")

DATABASE_URL = os.environ["DATABASE_URL"]
FAMILY_API_KEY = os.environ["FAMILY_API_KEY"]


class TransactionCreate(BaseModel):
    telegram_user_id: int
    type: str = "expense"
    amount: Decimal = Field(gt=0)
    category: str
    merchant: str | None = None
    description: str | None = None
    transaction_date: date | None = None

    source: str = "telegram"
    source_message_id: str


def verify_api_key(x_api_key: str):
    if x_api_key != FAMILY_API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Invalid API key"
        )


@app.get("/")
def root():
    return {
        "service": "Family API",
        "status": "online"
    }


@app.get("/health")
def health():
    try:
        with psycopg.connect(DATABASE_URL) as conn:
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


@app.post("/transactions")
def create_transaction(
    transaction: TransactionCreate,
    x_api_key: str = Header(...)
):
    verify_api_key(x_api_key)

    transaction_type = transaction.type.lower().strip()

    if transaction_type not in ("expense", "income"):
        raise HTTPException(
            status_code=400,
            detail="type must be expense or income"
        )

    category_name = transaction.category.strip()

    if not category_name:
        raise HTTPException(
            status_code=400,
            detail="category is required"
        )

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:

            # 1. Encontrar miembro por Telegram ID
            cur.execute(
                """
                SELECT id, household_id, name
                FROM family_members
                WHERE telegram_user_id = %s
                """,
                (transaction.telegram_user_id,)
            )

            member = cur.fetchone()

            if not member:
                raise HTTPException(
                    status_code=404,
                    detail="Family member not found"
                )

            member_id = member[0]
            household_id = member[1]
            member_name = member[2]

            # 2. Buscar o crear categoría
            cur.execute(
                """
                INSERT INTO categories (
                    household_id,
                    name,
                    type
                )
                VALUES (%s, %s, %s)
                ON CONFLICT (household_id, name, type)
                DO UPDATE SET active = TRUE
                RETURNING id
                """,
                (
                    household_id,
                    category_name,
                    transaction_type
                )
            )

            category_id = cur.fetchone()[0]

            # 3. Registrar transacción
            cur.execute(
                """
                INSERT INTO transactions (
                    household_id,
                    member_id,
                    category_id,
                    type,
                    amount,
                    merchant,
                    description,
                    transaction_date,
                    source,
                    source_message_id
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, COALESCE(%s, CURRENT_DATE),
                    %s, %s
                )
                ON CONFLICT (source, source_message_id)
                DO NOTHING
                RETURNING id, transaction_date
                """,
                (
                    household_id,
                    member_id,
                    category_id,
                    transaction_type,
                    transaction.amount,
                    transaction.merchant,
                    transaction.description,
                    transaction.transaction_date,
                    transaction.source,
                    transaction.source_message_id
                )
            )

            result = cur.fetchone()

            if result is None:
                return {
                    "status": "duplicate",
                    "message": "Transaction already registered"
                }

            transaction_id = result[0]
            saved_date = result[1]

            conn.commit()

    return {
        "status": "created",
        "transaction": {
            "id": transaction_id,
            "member": member_name,
            "type": transaction_type,
            "amount": str(transaction.amount),
            "category": category_name,
            "merchant": transaction.merchant,
            "date": str(saved_date)
        }
    }

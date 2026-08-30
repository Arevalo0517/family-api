import calendar
import os
import secrets

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

import psycopg

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field


# =========================================================
# CONFIG
# =========================================================

app = FastAPI(
    title="Family API",
    version="1.1.0"
)

DATABASE_URL = os.environ["DATABASE_URL"]
FAMILY_API_KEY = os.environ["FAMILY_API_KEY"]

FAMILY_TIMEZONE = os.environ.get(
    "FAMILY_TIMEZONE",
    "America/Tijuana"
)


# =========================================================
# MODELS
# =========================================================

class TransactionCreate(BaseModel):

    telegram_user_id: int

    type: Literal[
        "expense",
        "income"
    ] = "expense"

    amount: Decimal = Field(
        gt=0,
        decimal_places=2
    )

    category: str

    merchant: str | None = None
    description: str | None = None

    transaction_date: date | None = None

    source: str = "telegram"
    source_message_id: str


# =========================================================
# SECURITY
# =========================================================

def verify_api_key(
    x_api_key: str
):

    if not secrets.compare_digest(
        x_api_key,
        FAMILY_API_KEY
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid API key"
        )


# =========================================================
# HELPERS
# =========================================================

def get_member_context(
    cur,
    telegram_user_id: int
):

    cur.execute(
        """
        SELECT
            id,
            household_id,
            name

        FROM family_members

        WHERE telegram_user_id = %s
        """,
        (
            telegram_user_id,
        )
    )

    member = cur.fetchone()

    if not member:

        raise HTTPException(
            status_code=404,
            detail="Family member not found"
        )

    return {
        "member_id": member[0],
        "household_id": member[1],
        "member_name": member[2]
    }


def local_today():

    return datetime.now(
        ZoneInfo(
            FAMILY_TIMEZONE
        )
    ).date()


def decimal_string(
    value
):

    if value is None:
        return "0.00"

    return str(
        Decimal(value)
    )


# =========================================================
# BASIC ROUTES
# =========================================================

@app.get("/")
def root():

    return {
        "service": "Family API",
        "status": "online",
        "version": "1.1.0",
        "timezone": FAMILY_TIMEZONE
    }


@app.get("/health")
def health():

    try:

        with psycopg.connect(
            DATABASE_URL
        ) as conn:

            with conn.cursor() as cur:

                cur.execute(
                    "SELECT 1"
                )

                result = cur.fetchone()

        return {
            "status": "ok",
            "database": "connected",
            "test": result[0],
            "timezone": FAMILY_TIMEZONE
        }

    except Exception as e:

        return {
            "status": "error",
            "database": str(e)
        }


# =========================================================
# CREATE TRANSACTION
# =========================================================

@app.post("/transactions")
def create_transaction(
    transaction: TransactionCreate,
    x_api_key: str = Header(...)
):

    verify_api_key(
        x_api_key
    )

    transaction_type = (
        transaction
        .type
        .lower()
        .strip()
    )

    category_name = (
        transaction
        .category
        .strip()
    )

    if not category_name:

        raise HTTPException(
            status_code=400,
            detail="category is required"
        )

    if transaction.transaction_date:

        saved_transaction_date = (
            transaction
            .transaction_date
        )

    else:

        saved_transaction_date = (
            local_today()
        )

    with psycopg.connect(
        DATABASE_URL
    ) as conn:

        with conn.cursor() as cur:

            # =================================================
            # 1. Find family member
            # =================================================

            member = get_member_context(
                cur,
                transaction.telegram_user_id
            )

            member_id = (
                member["member_id"]
            )

            household_id = (
                member["household_id"]
            )

            member_name = (
                member["member_name"]
            )

            # =================================================
            # 2. Find existing category
            #    Case-insensitive
            # =================================================

            cur.execute(
                """
                SELECT id, name

                FROM categories

                WHERE household_id = %s
                  AND type = %s
                  AND LOWER(name) = LOWER(%s)

                LIMIT 1
                """,
                (
                    household_id,
                    transaction_type,
                    category_name
                )
            )

            category_row = (
                cur.fetchone()
            )

            if category_row:

                category_id = (
                    category_row[0]
                )

                category_name = (
                    category_row[1]
                )

            else:

                cur.execute(
                    """
                    INSERT INTO categories (
                        household_id,
                        name,
                        type
                    )

                    VALUES (
                        %s,
                        %s,
                        %s
                    )

                    RETURNING
                        id,
                        name
                    """,
                    (
                        household_id,
                        category_name,
                        transaction_type
                    )
                )

                category_row = (
                    cur.fetchone()
                )

                category_id = (
                    category_row[0]
                )

                category_name = (
                    category_row[1]
                )

            # =================================================
            # 3. Create transaction
            # =================================================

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
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s
                )

                ON CONFLICT (
                    source,
                    source_message_id
                )

                DO NOTHING

                RETURNING
                    id,
                    transaction_date
                """,
                (
                    household_id,
                    member_id,
                    category_id,
                    transaction_type,
                    transaction.amount,
                    transaction.merchant,
                    transaction.description,
                    saved_transaction_date,
                    transaction.source,
                    transaction.source_message_id
                )
            )

            result = (
                cur.fetchone()
            )

            # =================================================
            # Duplicate protection
            # =================================================

            if result is None:

                return {
                    "status": "duplicate",
                    "message": (
                        "Transaction already registered"
                    )
                }

            transaction_id = (
                result[0]
            )

            saved_date = (
                result[1]
            )

            conn.commit()

    return {

        "status": "created",

        "transaction": {

            "id": transaction_id,

            "member": (
                member_name
            ),

            "type": (
                transaction_type
            ),

            "amount": str(
                transaction.amount
            ),

            "category": (
                category_name
            ),

            "merchant": (
                transaction.merchant
            ),

            "description": (
                transaction.description
            ),

            "date": str(
                saved_date
            ),

            "source": (
                transaction.source
            )
        }
    }


# =========================================================
# LIST TRANSACTIONS
# =========================================================

@app.get("/transactions")
def list_transactions(

    telegram_user_id: int,

    scope: Literal[
        "household",
        "member"
    ] = "household",

    type: Literal[
        "expense",
        "income"
    ] | None = None,

    category: str | None = None,

    date_from: date | None = None,

    date_to: date | None = None,

    limit: int = Query(
        default=20,
        ge=1,
        le=100
    ),

    x_api_key: str = Header(...)
):

    verify_api_key(
        x_api_key
    )

    with psycopg.connect(
        DATABASE_URL
    ) as conn:

        with conn.cursor() as cur:

            member = get_member_context(
                cur,
                telegram_user_id
            )

            household_id = (
                member["household_id"]
            )

            member_id = (
                member["member_id"]
            )

            conditions = [
                "t.household_id = %s"
            ]

            params = [
                household_id
            ]

            if scope == "member":

                conditions.append(
                    "t.member_id = %s"
                )

                params.append(
                    member_id
                )

            if type:

                conditions.append(
                    "t.type = %s"
                )

                params.append(
                    type
                )

            if category:

                conditions.append(
                    "LOWER(c.name) = LOWER(%s)"
                )

                params.append(
                    category.strip()
                )

            if date_from:

                conditions.append(
                    "t.transaction_date >= %s"
                )

                params.append(
                    date_from
                )

            if date_to:

                conditions.append(
                    "t.transaction_date <= %s"
                )

                params.append(
                    date_to
                )

            where_clause = (
                " AND ".join(
                    conditions
                )
            )

            query = f"""
                SELECT
                    t.id,
                    fm.name,
                    t.type,
                    t.amount,
                    c.name,
                    t.merchant,
                    t.description,
                    t.transaction_date,
                    t.source,
                    t.created_at

                FROM transactions t

                LEFT JOIN family_members fm
                    ON fm.id = t.member_id

                LEFT JOIN categories c
                    ON c.id = t.category_id

                WHERE {where_clause}

                ORDER BY
                    t.transaction_date DESC,
                    t.id DESC

                LIMIT %s
            """

            params.append(
                limit
            )

            cur.execute(
                query,
                params
            )

            rows = (
                cur.fetchall()
            )

    transactions = []

    for row in rows:

        transactions.append({

            "id": row[0],

            "member": row[1],

            "type": row[2],

            "amount": decimal_string(
                row[3]
            ),

            "category": row[4],

            "merchant": row[5],

            "description": row[6],

            "date": str(
                row[7]
            ),

            "source": row[8],

            "created_at": (
                row[9].isoformat()
                if row[9]
                else None
            )
        })

    return {

        "status": "ok",

        "scope": scope,

        "count": len(
            transactions
        ),

        "transactions": (
            transactions
        )
    }


# =========================================================
# FINANCE SUMMARY
# =========================================================

@app.get("/finance/summary")
def finance_summary(

    telegram_user_id: int,

    scope: Literal[
        "household",
        "member"
    ] = "household",

    date_from: date | None = None,

    date_to: date | None = None,

    category: str | None = None,

    x_api_key: str = Header(...)
):

    verify_api_key(
        x_api_key
    )

    today = (
        local_today()
    )

    # -----------------------------------------------------
    # Default period:
    # current local month
    # -----------------------------------------------------

    if date_from is None:

        date_from = date(
            today.year,
            today.month,
            1
        )

    if date_to is None:

        last_day = (
            calendar.monthrange(
                today.year,
                today.month
            )[1]
        )

        date_to = date(
            today.year,
            today.month,
            last_day
        )

    if date_from > date_to:

        raise HTTPException(
            status_code=400,
            detail=(
                "date_from cannot be "
                "after date_to"
            )
        )

    with psycopg.connect(
        DATABASE_URL
    ) as conn:

        with conn.cursor() as cur:

            member = get_member_context(
                cur,
                telegram_user_id
            )

            household_id = (
                member["household_id"]
            )

            member_id = (
                member["member_id"]
            )

            conditions = [

                "t.household_id = %s",

                "t.transaction_date >= %s",

                "t.transaction_date <= %s"
            ]

            params = [
                household_id,
                date_from,
                date_to
            ]

            if scope == "member":

                conditions.append(
                    "t.member_id = %s"
                )

                params.append(
                    member_id
                )

            if category:

                conditions.append(
                    "LOWER(c.name) = LOWER(%s)"
                )

                params.append(
                    category.strip()
                )

            where_clause = (
                " AND ".join(
                    conditions
                )
            )

            # =================================================
            # Main totals
            # =================================================

            cur.execute(
                f"""
                SELECT

                    COALESCE(
                        SUM(
                            CASE
                                WHEN t.type = 'expense'
                                THEN t.amount
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_expense,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN t.type = 'income'
                                THEN t.amount
                                ELSE 0
                            END
                        ),
                        0
                    ) AS total_income,

                    COUNT(*)

                FROM transactions t

                LEFT JOIN categories c
                    ON c.id = t.category_id

                WHERE {where_clause}
                """,
                params
            )

            totals = (
                cur.fetchone()
            )

            total_expense = (
                totals[0]
            )

            total_income = (
                totals[1]
            )

            transaction_count = (
                totals[2]
            )

            # =================================================
            # By category
            # =================================================

            cur.execute(
                f"""
                SELECT
                    t.type,
                    c.name,
                    SUM(t.amount) AS total,
                    COUNT(*) AS transaction_count

                FROM transactions t

                LEFT JOIN categories c
                    ON c.id = t.category_id

                WHERE {where_clause}

                GROUP BY
                    t.type,
                    c.name

                ORDER BY
                    total DESC
                """,
                params
            )

            category_rows = (
                cur.fetchall()
            )

            # =================================================
            # By family member
            # =================================================

            cur.execute(
                f"""
                SELECT
                    fm.name,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN t.type = 'expense'
                                THEN t.amount
                                ELSE 0
                            END
                        ),
                        0
                    ) AS expenses,

                    COALESCE(
                        SUM(
                            CASE
                                WHEN t.type = 'income'
                                THEN t.amount
                                ELSE 0
                            END
                        ),
                        0
                    ) AS income,

                    COUNT(*)

                FROM transactions t

                LEFT JOIN categories c
                    ON c.id = t.category_id

                LEFT JOIN family_members fm
                    ON fm.id = t.member_id

                WHERE {where_clause}

                GROUP BY
                    fm.id,
                    fm.name

                ORDER BY
                    expenses DESC
                """,
                params
            )

            member_rows = (
                cur.fetchall()
            )

    by_category = []

    for row in category_rows:

        by_category.append({

            "type": row[0],

            "category": row[1],

            "total": decimal_string(
                row[2]
            ),

            "transactions": row[3]
        })

    by_member = []

    for row in member_rows:

        by_member.append({

            "member": row[0],

            "expenses": decimal_string(
                row[1]
            ),

            "income": decimal_string(
                row[2]
            ),

            "transactions": row[3]
        })

    balance = (
        Decimal(total_income)
        -
        Decimal(total_expense)
    )

    return {

        "status": "ok",

        "scope": scope,

        "period": {
            "from": str(
                date_from
            ),
            "to": str(
                date_to
            )
        },

        "filters": {
            "category": category
        },

        "summary": {

            "expenses": decimal_string(
                total_expense
            ),

            "income": decimal_string(
                total_income
            ),

            "balance": decimal_string(
                balance
            ),

            "transactions": (
                transaction_count
            )
        },

        "by_category": (
            by_category
        ),

        "by_member": (
            by_member
        )
    }

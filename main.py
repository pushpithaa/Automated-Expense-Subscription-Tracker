import os
import re
from datetime import date, datetime
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

try:
    from database import supabase
except Exception:
    supabase = None

MEMORY_EXPENSES: list[dict[str, Any]] = []
MEMORY_SUBSCRIPTIONS: list[dict[str, Any]] = []
_EXP_COUNTER = 1
_SUB_COUNTER = 1

app = FastAPI(title="Expense & Subscription Tracker API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SMSParseRequest(BaseModel):
    text: str = Field(..., min_length=3)


class ExpenseCreate(BaseModel):
    title: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    category: str = "General"
    payment_mode: str = "UPI"
    date: str = Field(default_factory=lambda: date.today().isoformat())


class SubscriptionCreate(BaseModel):
    name: str = Field(..., min_length=1)
    amount: float = Field(..., gt=0)
    billing_cycle: Literal["monthly", "yearly"] = "monthly"
    next_billing_date: str
    status: Literal["active", "paused"] = "active"


class SubscriptionPatch(BaseModel):
    status: Literal["active", "paused"]


def _detect_category(text: str) -> str:
    low = text.lower()
    mapping = {
        "Food": ("swiggy", "zomato", "cafe", "coffee", "restaurant", "food", "blinkit", "zepto"),
        "Transport": ("uber", "ola", "rapido", "metro", "irctc", "fuel", "petrol", "diesel"),
        "Shopping": ("amazon", "flipkart", "myntra", "ajio", "mall", "nykaa"),
        "Bills": ("electricity", "tneb", "airtel", "jio", "vi", "broadband", "recharge", "bill"),
        "Entertainment": ("netflix", "spotify", "prime", "hotstar", "bookmyshow", "movie"),
    }
    for cat, words in mapping.items():
        if any(w in low for w in words):
            return cat
    return "General"


def _detect_payment_mode(text: str) -> str:
    low = text.lower()
    if "upi" in low:
        return "UPI"
    if "credit" in low:
        return "Credit Card"
    if "debit" in low and "card" in low:
        return "Debit Card"
    if "netbanking" in low or "imps" in low or "neft" in low:
        return "NetBanking"
    return "UPI"


def _parse_amount(text: str) -> float:
    patterns = [
        r"(?:rs\.?|inr|₹)\s*([0-9,]+(?:\.[0-9]{1,2})?)",
        r"([0-9,]+(?:\.[0-9]{1,2})?)\s*(?:rs\.?|inr|₹)",
        r"debited\s+(?:for\s+)?([0-9,]+(?:\.[0-9]{1,2})?)",
    ]
    for pat in patterns:
        match = re.search(pat, text, flags=re.IGNORECASE)
        if match:
            val = float(match.group(1).replace(",", ""))
            if val > 0:
                return val
    raise HTTPException(status_code=400, detail="Could not detect a valid amount from SMS.")


def _parse_merchant(text: str) -> str:
    match = re.search(
        r"\bto\s+([A-Za-z0-9&._ -]{2,30}?)(?=\s+on\b|\s+via\b|\s+ref\b|$)",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        return match.group(1).strip().title()
    return "SMS Expense"


def _parse_date(text: str) -> str:
    match = re.search(r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b", text)
    if match:
        raw = match.group(1).replace("/", "-")
        parts = raw.split("-")
        day, month, year = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        if len(year) == 2:
            year = f"20{year}"
        try:
            return datetime.strptime(f"{year}-{month}-{day}", "%Y-%m-%d").date().isoformat()
        except ValueError:
            pass
    return date.today().isoformat()


def _db_mode() -> str:
    return "supabase" if supabase is not None else "memory"


def _fetch_expenses() -> list[dict[str, Any]]:
    if supabase is not None:
        res = supabase.table("expenses").select("*").order("id", desc=True).execute()
        return res.data or []
    return list(reversed(MEMORY_EXPENSES))


def _fetch_subscriptions() -> list[dict[str, Any]]:
    if supabase is not None:
        res = supabase.table("subscriptions").select("*").order("id", desc=True).execute()
        return res.data or []
    return list(reversed(MEMORY_SUBSCRIPTIONS))


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "ok", "database": _db_mode()}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "database": _db_mode()}


@app.get("/expenses")
def list_expenses() -> list[dict[str, Any]]:
    return _fetch_expenses()


@app.post("/expenses", status_code=201)
def create_expense(payload: ExpenseCreate) -> dict[str, Any]:
    global _EXP_COUNTER
    row = payload.model_dump()
    if supabase is not None:
        res = supabase.table("expenses").insert(row).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Failed to insert expense.")
        return res.data[0]
    row["id"] = _EXP_COUNTER
    _EXP_COUNTER += 1
    MEMORY_EXPENSES.append(row)
    return row


@app.post("/parse-sms", status_code=201)
def parse_sms(payload: SMSParseRequest) -> dict[str, Any]:
    expense = ExpenseCreate(
        title=_parse_merchant(payload.text),
        amount=_parse_amount(payload.text),
        category=_detect_category(payload.text),
        payment_mode=_detect_payment_mode(payload.text),
        date=_parse_date(payload.text),
    )
    return create_expense(expense)


@app.delete("/expenses/{expense_id}")
def delete_expense(expense_id: str) -> dict[str, Any]:
    if supabase is not None:
        res = supabase.table("expenses").delete().eq("id", expense_id).execute()
        return {"deleted": expense_id, "rows": len(res.data or [])}
    global MEMORY_EXPENSES
    before = len(MEMORY_EXPENSES)
    MEMORY_EXPENSES = [e for e in MEMORY_EXPENSES if str(e.get("id")) != str(expense_id)]
    return {"deleted": expense_id, "rows": before - len(MEMORY_EXPENSES)}


@app.get("/subscriptions")
def list_subscriptions() -> list[dict[str, Any]]:
    return _fetch_subscriptions()


@app.post("/subscriptions", status_code=201)
def create_subscription(payload: SubscriptionCreate) -> dict[str, Any]:
    global _SUB_COUNTER
    row = payload.model_dump()
    if supabase is not None:
        res = supabase.table("subscriptions").insert(row).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Failed to insert subscription.")
        return res.data[0]
    row["id"] = _SUB_COUNTER
    _SUB_COUNTER += 1
    MEMORY_SUBSCRIPTIONS.append(row)
    return row


@app.patch("/subscriptions/{sub_id}")
def update_subscription(sub_id: str, payload: SubscriptionPatch) -> dict[str, Any]:
    if supabase is not None:
        res = (
            supabase.table("subscriptions")
            .update({"status": payload.status})
            .eq("id", sub_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Subscription not found.")
        return res.data[0]
    for sub in MEMORY_SUBSCRIPTIONS:
        if str(sub.get("id")) == str(sub_id):
            sub["status"] = payload.status
            return sub
    raise HTTPException(status_code=404, detail="Subscription not found.")


@app.delete("/subscriptions/{sub_id}")
def delete_subscription(sub_id: str) -> dict[str, Any]:
    if supabase is not None:
        res = supabase.table("subscriptions").delete().eq("id", sub_id).execute()
        return {"deleted": sub_id, "rows": len(res.data or [])}
    global MEMORY_SUBSCRIPTIONS
    before = len(MEMORY_SUBSCRIPTIONS)
    MEMORY_SUBSCRIPTIONS = [s for s in MEMORY_SUBSCRIPTIONS if str(s.get("id")) != str(sub_id)]
    return {"deleted": sub_id, "rows": before - len(MEMORY_SUBSCRIPTIONS)}


@app.get("/dashboard/summary")
def dashboard_summary() -> dict[str, Any]:
    expenses = _fetch_expenses()
    subs = _fetch_subscriptions()

    total_spent = 0.0
    by_category: dict[str, float] = {}
    for exp in expenses:
        amt = float(exp.get("amount") or 0)
        cat = exp.get("category") or "General"
        total_spent += amt
        by_category[cat] = round(by_category.get(cat, 0.0) + amt, 2)

    active_subs = [s for s in subs if (s.get("status") or "active") == "active"]
    monthly_sub_cost = 0.0
    for sub in active_subs:
        amt = float(sub.get("amount") or 0)
        cycle = (sub.get("billing_cycle") or "monthly").lower()
        monthly_sub_cost += amt / 12.0 if cycle == "yearly" else amt

    return {
        "database": _db_mode(),
        "total_spent": round(total_spent, 2),
        "by_category": by_category,
        "active_subscriptions": len(active_subs),
        "monthly_sub_cost": round(monthly_sub_cost, 2),
    }
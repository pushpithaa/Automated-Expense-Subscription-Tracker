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

def _db_mode() -> str:
    return "supabase" if supabase is not None else "memory"

def _fetch_expenses() -> list[dict[str, Any]]:
    if supabase is not None:
        return supabase.table("expenses").select("*").order("id", desc=True).execute().data or []
    return list(reversed(MEMORY_EXPENSES))

def _fetch_subscriptions() -> list[dict[str, Any]]:
    if supabase is not None:
        return supabase.table("subscriptions").select("*").order("id", desc=True).execute().data or []
    return list(reversed(MEMORY_SUBSCRIPTIONS))

@app.get("/")
def root() -> dict[str, str]:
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
    low = payload.text.lower()
    amt_m = re.search(r"(?:rs\.?|inr|₹)\s*([0-9,]+(?:\.[0-9]{1,2})?)", payload.text, re.I)
    if not amt_m:
        raise HTTPException(status_code=400, detail="Could not detect amount.")
    merch_m = re.search(r"\bto\s+([A-Za-z0-9&._ -]{2,30}?)(?=\s+on\b|\s+via\b|$)", payload.text, re.I)
    cat = "Food" if any(k in low for k in ("swiggy", "zomato", "cafe", "food")) else "General"
    mode = "UPI" if "upi" in low else "Card"
    return create_expense(ExpenseCreate(
        title=(merch_m.group(1).strip().title() if merch_m else "SMS Expense"),
        amount=float(amt_m.group(1).replace(",", "")),
        category=cat,
        payment_mode=mode,
        date=date.today().isoformat(),
    ))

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
        res = supabase.table("subscriptions").update({"status": payload.status}).eq("id", sub_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Subscription not found.")
        return res.data[0]
    for s in MEMORY_SUBSCRIPTIONS:
        if str(s.get("id")) == str(sub_id):
            s["status"] = payload.status
            return s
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
    total_spent = sum(float(e.get("amount") or 0) for e in expenses)
    by_category: dict[str, float] = {}
    for e in expenses:
        c = e.get("category") or "General"
        by_category[c] = round(by_category.get(c, 0.0) + float(e.get("amount") or 0), 2)
    active = [s for s in subs if (s.get("status") or "active") == "active"]
    monthly = sum((float(s.get("amount") or 0) / 12.0) if s.get("billing_cycle") == "yearly" else float(s.get("amount") or 0) for s in active)
    return {
        "database": _db_mode(),
        "total_spent": round(total_spent, 2),
        "by_category": by_category,
        "active_subscriptions": len(active),
        "monthly_sub_cost": round(monthly, 2),
    }

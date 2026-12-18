import re
from datetime import datetime

CATEGORIES = {
    "Food": ["swiggy", "zomato", "cafe", "coffee", "restaurant", "dining", " Dominos", "pizza", "blinkit", "zepto", "instamart"],
    "Travel": ["uber", "ola", "rapido", "metro", "irctc", "train", "bus", "flight", "petrol", "fuel", "shell", "hpcl"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "meesho", "mall", "store"],
    "Bills & Subscriptions": ["netflix", "spotify", "youtube", "jio", "airtel", "vi", "electricity", "bescom", "tneb", "broadband", "wifi"],
    "Health": ["apollo", "pharmacy", "medplus", "hospital", "clinic", "doctor"],
}

def _detect_category(text_lower: str) -> str:
    for category, keywords in CATEGORIES.items():
        if any(kw.strip() in text_lower for kw in keywords):
            return category
    return "General"

def _detect_mode(text_lower: str) -> str:
    if "upi" in text_lower:
        return "UPI"
    if "credit" in text_lower or "cc " in text_lower:
        return "Credit Card"
    if "debit" in text_lower:
        return "Debit Card"
    if "netbanking" in text_lower or "imps" in text_lower or "neft" in text_lower:
        return "Bank Transfer"
    return "UPI"

def _extract_amount(text: str) -> float:
    patterns = [
        r"(?:rs\.?|inr|₹)\s*([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)",
        r"([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)\s*(?:rs\.?|inr|₹)",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return float(m.group(1).replace(",", ""))
    return 0.0

def _extract_title(text: str) -> str:
    m = re.search(r"(?:to|at|for)\s+([A-Za-z0-9 &._-]+?)(?:\s+on\b|\s+via\b|\s+using\b|$)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip().title()
    return "SMS Expense"

def _extract_date(text: str) -> str:
    m = re.search(r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b", text)
    if m:
        raw = m.group(1)
        for fmt in ("%d-%m-%y", "%d-%m-%Y", "%d/%m/%y", "%d/%m/%Y"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return datetime.now().strftime("%Y-%m-%d")

def parse_sms_text(text: str) -> dict:
    cleaned = " ".join(text.strip().split())
    lower = cleaned.lower()
    return {
        "title": _extract_title(cleaned),
        "amount": _extract_amount(cleaned),
        "category": _detect_category(lower),
        "payment_mode": _detect_mode(lower),
        "date": _extract_date(cleaned),
    }

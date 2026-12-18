import re
from datetime import date

CATEGORY_RULES = {
    "Food": ["swiggy", "zomato", "canteen", "tea", "coffee", "restaurant", "dominos", "kfc"],
    "Travel": ["uber", "ola", "rapido", "metro", "bus", "petrol", "fuel", "irctc"],
    "Subscription": ["netflix", "spotify", "prime", "youtube", "hotstar", "icloud", "chatgpt"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "meesho"],
    "College": ["college", "exam", "fee", "xerox", "book", "stationery"],
}

def detect_category(text: str) -> str:
    lower = text.lower()
    for category, keywords in CATEGORY_RULES.items():
        if any(word in lower for word in keywords):
            return category
    return "Other"

def parse_expense_text(raw_text: str) -> dict:
    # Extract amount (supports Rs.250, INR 1,250.50, ₹120, or plain number)
    amount_match = re.search(r"(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d{1,2})?)", raw_text, re.IGNORECASE)
    amount = float(amount_match.group(1).replace(",", "")) if amount_match else 0.0

    # Extract merchant (looks after 'to', 'at', or 'for')
    merchant_match = re.search(r"(?:to|at|for)\s+([A-Za-z0-9 &.-]+?)(?:\s+on|\s+via|\s+ref|\.|$)", raw_text, re.IGNORECASE)
    title = merchant_match.group(1).strip() if merchant_match else raw_text[:40].strip()

    # Detect payment mode
    lower = raw_text.lower()
    if "upi" in lower or "gpay" in lower or "phonepe" in lower or "paytm" in lower:
        payment_mode = "UPI"
    elif "card" in lower or "visa" in lower or "mastercard" in lower:
        payment_mode = "Card"
    elif "cash" in lower:
        payment_mode = "Cash"
    else:
        payment_mode = "UPI"

    return {
        "title": title,
        "amount": amount,
        "category": detect_category(raw_text),
        "payment_mode": payment_mode,
        "date": str(date.today()),
        "source": "auto-parsed",
    }
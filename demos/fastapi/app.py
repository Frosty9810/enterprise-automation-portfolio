from fastapi import FastAPI
from pydantic import BaseModel, NonNegativeInt, PositiveInt

app = FastAPI()


class Invoice(BaseModel):
    amount_cents: PositiveInt
    paid_cents: NonNegativeInt = 0


@app.post("/invoices/balance")
def invoice_balance(invoice: Invoice) -> dict[str, int]:
    return {"balance_cents": max(0, invoice.amount_cents - invoice.paid_cents)}

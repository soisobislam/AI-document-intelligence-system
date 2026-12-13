"""Synthetic, labelled invoice generator used by the tests and the evaluation.

Every generated file comes with its ground truth, so extraction accuracy can be
measured exactly. Layouts, number/date formats, currencies and scan quality
vary on purpose.
"""

import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from decimal import Decimal

SUPPLIERS = [
    "Northwind Traders Ltd",
    "Bengal Office Supplies",
    "Acme Industrial Corp",
    "Blue River Logistics",
    "Globex Consulting GmbH",
    "Sunrise Printing House",
    "Delta Electronics Inc",
    "Green Leaf Catering",
    "Orion Software Solutions",
    "Meghna Steel Works",
    "Pinnacle Cleaning Services",
    "Atlas Freight Co",
]
CUSTOMERS = [
    "Contoso Pharmaceuticals",
    "Fabrikam Retail Ltd",
    "Dhaka Textile Mills",
    "Initech Holdings",
    "Umbrella Health Group",
    "Wayne Manufacturing",
    "Stark Apparel Ltd",
    "Hooli Bangladesh",
]
PRODUCTS = [
    ("A4 Paper Ream", 4, 9),
    ("Toner Cartridge", 35, 90),
    ("Consulting Hours", 40, 150),
    ("Office Chair", 80, 240),
    ("Freight Charges", 50, 400),
    ("Network Switch", 120, 600),
    ("Cleaning Service", 60, 300),
    ("Catering Package", 100, 900),
    ("Software License", 200, 1200),
    ("Steel Rods", 10, 45),
    ("Printed Brochures", 1, 3),
    ("Maintenance Visit", 75, 250),
]
CURRENCIES = [("USD", "$"), ("EUR", "€"), ("GBP", "£"), ("BDT", "BDT ")]
TAX_RATES = [Decimal("0"), Decimal("0.05"), Decimal("0.075"), Decimal("0.10"), Decimal("0.15")]
CENT = Decimal("0.01")


@dataclass
class Item:
    description: str
    quantity: int
    unit_price: Decimal
    amount: Decimal


@dataclass
class InvoiceSpec:
    invoice_number: str
    invoice_date: date
    supplier_name: str
    customer_name: str | None
    currency: str
    symbol: str
    items: list[Item]
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    tax_rate: Decimal
    date_format: str = "%Y-%m-%d"
    layout: str = "labeled"
    injected_error: str | None = None  # validation rule this invoice should trigger
    printed: dict = field(default_factory=dict)  # values as printed when an error is injected

    def truth(self) -> dict:
        """Ground truth = what is printed on the document."""
        return {
            "invoice_number": self.invoice_number,
            "invoice_date": self.invoice_date.isoformat(),
            "supplier_name": self.supplier_name,
            "customer_name": self.customer_name,
            "subtotal": str(self.subtotal),
            "tax": str(self.tax),
            "total": str(self.printed.get("total", self.total)),
            "currency": self.currency,
            "line_items": [
                {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(i).items()} for i in self.items
            ],
        }


def random_invoice(rng: random.Random, index: int, inject_error: str | None = None) -> InvoiceSpec:
    number_style = rng.choice(["INV-{y}-{n:04d}", "{n:06d}", "INV{n:05d}", "BL/{y}/{n:03d}", "NW-{n:04d}-A"])
    issued = date(2026, 1, 1) + timedelta(days=rng.randint(0, 330))
    currency, symbol = rng.choice(CURRENCIES)
    items = []
    for description, low, high in rng.sample(PRODUCTS, rng.randint(1, 5)):
        qty = rng.randint(1, 20)
        price = Decimal(rng.randint(low * 100, high * 100)) / 100
        items.append(Item(description, qty, price, (price * qty).quantize(CENT)))
    subtotal = sum((i.amount for i in items), Decimal("0"))
    rate = rng.choice(TAX_RATES)
    tax = (subtotal * rate).quantize(CENT)
    spec = InvoiceSpec(
        invoice_number=number_style.format(y=issued.year, n=1000 + index * 7),
        invoice_date=issued,
        supplier_name=rng.choice(SUPPLIERS),
        customer_name=rng.choice(CUSTOMERS),
        currency=currency,
        symbol=symbol,
        items=items,
        subtotal=subtotal,
        tax=tax,
        total=subtotal + tax,
        tax_rate=rate,
        # Day-first, month-name and ISO formats; never ambiguous dd/mm vs mm/dd here.
        date_format=rng.choice(["%Y-%m-%d", "%d %b %Y", "%B %d, %Y", "%d-%b-%Y", "%d.%m.%Y"]),
        layout=rng.choice(["labeled", "header", "compact"]),
    )
    if inject_error == "TOTAL_MISMATCH":
        spec.injected_error = inject_error
        spec.printed["total"] = spec.total + Decimal("25.00")
    return spec


def money(spec: InvoiceSpec, value: Decimal) -> str:
    return f"{spec.symbol}{value:,.2f}"

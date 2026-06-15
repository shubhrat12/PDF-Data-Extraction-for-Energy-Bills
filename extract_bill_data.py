"""
extract_bill_data.py
--------------------
Extracts key fields from an energy bill PDF and saves them to JSON and CSV.

Usage:
    python extract_bill_data.py <path_to_bill.pdf> [--output-dir ./output]

Dependencies:
    pip install pdfplumber

Extracted fields
----------------
- account_number       str
- customer_name        str
- bill_date            date  (YYYY-MM-DD)
- due_date             date  (YYYY-MM-DD)
- billing_period_start date  (YYYY-MM-DD)
- billing_period_end   date  (YYYY-MM-DD)
- meter_id             str
- previous_reading_kwh float
- current_reading_kwh  float
- total_consumption_kwh float
- subtotal_usd         float
- tax_usd              float
- total_amount_due_usd float
"""

import re
import json
import csv
import sys
import argparse
from pathlib import Path
from datetime import datetime

import pdfplumber


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def clean_number(raw: str) -> float:
    """Remove currency symbols, commas, whitespace then cast to float."""
    cleaned = re.sub(r"[$,\s]", "", raw.strip())
    return float(cleaned)


def parse_date(raw: str) -> str:
    """Try several common date formats; return ISO 8601 string YYYY-MM-DD."""
    raw = raw.strip()
    formats = [
        "%Y-%m-%d",   # 2024-02-01
        "%d/%m/%Y",   # 01/02/2024
        "%m/%d/%Y",   # 02/01/2024
        "%B %d, %Y",  # February 1, 2024
        "%b %d, %Y",  # Feb 1, 2024
        "%d-%b-%Y",   # 01-Feb-2024
    ]
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date format: {raw!r}")


def first_match(pattern: str, text: str, group: int = 1) -> str | None:
    """Return first capture group of pattern in text, or None."""
    m = re.search(pattern, text, re.IGNORECASE)
    return m.group(group).strip() if m else None


# ---------------------------------------------------------------------------
# Core extraction
# ---------------------------------------------------------------------------

def extract_text(pdf_path: str) -> str:
    """Concatenate text from all pages using pdfplumber."""
    full_text = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            t = page.extract_text(x_tolerance=3, y_tolerance=3)
            if t:
                full_text.append(t)
    return "\n".join(full_text)


def parse_fields(text: str) -> dict:
    """Apply regex patterns to extract and clean each target field."""

    def req(value, field_name):
        if value is None:
            raise ValueError(f"Could not extract required field: {field_name}")
        return value

    raw = {
        "account_number": first_match(
            r"Account\s+Number[:\s]+([A-Z0-9\-]+)", text),
        "customer_name": first_match(
            r"Customer\s+Name[:\s]+(.+?)\s+Due\s+Date", text),
        "bill_date": first_match(
            r"Bill\s+Date[:\s]+(\d{4}-\d{2}-\d{2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", text),
        "due_date": first_match(
            r"Due\s+Date[:\s]+(\d{4}-\d{2}-\d{2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", text),
        "billing_period_start": first_match(
            r"Period\s+Start[:\s]+(\d{4}-\d{2}-\d{2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", text),
        "billing_period_end": first_match(
            r"Period\s+End[:\s]+(\d{4}-\d{2}-\d{2}|\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})", text),
        "meter_id": first_match(
            r"Meter\s+ID[:\s]+([A-Z0-9\-]+)", text),
        "previous_reading_raw": first_match(
            r"Previous\s+Reading[:\s]+([\d,\.]+)\s*kWh", text),
        "current_reading_raw": first_match(
            r"Current\s+Reading[:\s]+([\d,\.]+)\s*kWh", text),
        "total_consumption_raw": first_match(
            r"Total\s+Consumption[:\s]+([\d,\.]+)\s*kWh", text),
        "subtotal_raw": first_match(
            r"Subtotal[\s\$]+([\d,\.]+)", text),
        "tax_raw": first_match(
            r"HST\s*\(\d+%\)\s+\$?([\d,\.]+)", text),
        "total_raw": first_match(
            r"TOTAL\s+AMOUNT\s+DUE[\s\$]+([\d,\.]+)", text),
    }

    result = {}

    # Strings
    result["account_number"]   = req(raw["account_number"], "account_number")
    result["customer_name"]    = req(raw["customer_name"],  "customer_name").strip()
    result["meter_id"]         = req(raw["meter_id"],       "meter_id")

    # Dates → ISO 8601
    result["bill_date"]             = parse_date(req(raw["bill_date"],             "bill_date"))
    result["due_date"]              = parse_date(req(raw["due_date"],              "due_date"))
    result["billing_period_start"]  = parse_date(req(raw["billing_period_start"],  "billing_period_start"))
    result["billing_period_end"]    = parse_date(req(raw["billing_period_end"],    "billing_period_end"))

    # Numbers
    result["previous_reading_kwh"]   = clean_number(req(raw["previous_reading_raw"],   "previous_reading"))
    result["current_reading_kwh"]    = clean_number(req(raw["current_reading_raw"],    "current_reading"))
    result["total_consumption_kwh"]  = clean_number(req(raw["total_consumption_raw"],  "total_consumption"))
    result["subtotal_usd"]           = clean_number(req(raw["subtotal_raw"],           "subtotal"))
    result["tax_usd"]                = clean_number(req(raw["tax_raw"],                "tax"))
    result["total_amount_due_usd"]   = clean_number(req(raw["total_raw"],              "total_amount_due"))

    return result


# ---------------------------------------------------------------------------
# Output writers
# ---------------------------------------------------------------------------

def write_json(data: dict, path: Path) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"  JSON → {path}")


def write_csv(data: dict, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(data.keys()))
        writer.writeheader()
        writer.writerow(data)
    print(f"  CSV  → {path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Extract key fields from an energy bill PDF.")
    parser.add_argument("pdf", help="Path to the energy bill PDF")
    parser.add_argument("--output-dir", default=".", help="Directory for output files (default: current dir)")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"ERROR: File not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = pdf_path.stem

    print(f"\nExtracting data from: {pdf_path}")
    text = extract_text(str(pdf_path))

    print("Parsing fields...")
    data = parse_fields(text)

    print("Writing output files:")
    write_json(data, output_dir / f"{stem}_extracted.json")
    write_csv(data,  output_dir / f"{stem}_extracted.csv")

    print("\nExtracted data summary:")
    print(json.dumps(data, indent=2))
    return data


if __name__ == "__main__":
    main()

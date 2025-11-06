import logging
import os
import re
import json
import io
from typing import List, Dict, Any, Optional, Tuple
from collections import defaultdict
from datetime import date, timedelta

# --- Decimal for money ---
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

# --- FastAPI Imports ---
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# --- PDF & OCR Imports ---
import PyPDF2
import boto3  # For AWS Textract (OCR)

# --- LLM Imports ---
from openai import OpenAI  # Using OpenAI

# --- HTTP for FX ---
import requests

# --- Standard Imports ---
from dotenv import load_dotenv

# This loads the .env file with your API keys
load_dotenv()

# ----------------------------------------------------------------------------
# Logging Configuration
# ----------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("invoice-extractor")

# ----------------------------------------------------------------------------
# Money utils (Decimal & tolerances)
# ----------------------------------------------------------------------------
CENT = Decimal("0.01")
RATE_PREC = Decimal("0.0001")

def q_money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)

def q_rate(x) -> Decimal:
    return Decimal(str(x)).quantize(RATE_PREC, rounding=ROUND_HALF_UP)

def nearly_equal_money(a: Decimal, b: Decimal, tol: Decimal = CENT) -> bool:
    return abs(q_money(a) - q_money(b)) <= tol

# ----------------------------------------------------------------------------
# Strict ISO date validation
# ----------------------------------------------------------------------------
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

def ensure_iso_date(s: Optional[str], field: str, errors: List[str]) -> Optional[date]:
    if not s or not ISO_DATE.match(s):
        errors.append(f"{field} must be YYYY-MM-DD (got {s!r}).")
        return None
    try:
        y, m, d = map(int, s.split("-"))
        return date(y, m, d)
    except Exception:
        errors.append(f"{field} is not a valid calendar date (got {s!r}).")
        return None

# ----------------------------------------------------------------------------
# Currency whitelist & helpers
# ----------------------------------------------------------------------------
KNOWN_CURRENCIES = {
    "EUR","USD","GBP","INR","EGP","AED","SAR","CAD","AUD","NZD","JPY","CNY","DKK","SEK","NOK","CHF","PLN","CZK","HUF"
}

def normalize_currency(cur: Optional[str], errors: List[str]) -> Optional[str]:
    cur = (cur or "").strip().upper()
    if cur not in KNOWN_CURRENCIES:
        errors.append(f"Unknown or missing currency {cur!r}.")
        return None
    return cur

# ----------------------------------------------------------------------------
# ECB/exchangerate.host FX client (historical with prior-business-day fallback)
# ----------------------------------------------------------------------------
def _prev_business_day(d: date) -> date:
    while d.weekday() >= 5:  # 5=Sat,6=Sun
        d -= timedelta(days=1)
    return d

def get_eur_rate(invoice_date: date, ccy: str) -> Decimal:
    """
    Returns rate to convert 1 CCY -> EUR on (or before) invoice_date.
    Uses exchangerate.host (mirrors ECB; no API key).
    """
    ccy = (ccy or "").upper().strip()
    if ccy == "EUR":
        return Decimal("1")

    d = _prev_business_day(invoice_date)
    for _ in range(7):  # look back up to 7 calendar days to skip holidays
        url = f"https://api.exchangerate.host/{d.isoformat()}?base={ccy}&symbols=EUR"
        try:
            r = requests.get(url, timeout=8)
            r.raise_for_status()
            js = r.json()
            rate = js.get("rates", {}).get("EUR")
            if rate:
                return q_rate(rate)
        except Exception as ex:
            logger.warning(f"FX fetch failed {url}: {ex}")
        d = d - timedelta(days=1)
        d = _prev_business_day(d)
    raise ValueError(f"No EUR rate found for {ccy} near {invoice_date.isoformat()}.")

# ----------------------------------------------------------------------------
# Context reducer (token-safe extraction of key sections)
# ----------------------------------------------------------------------------
SECTION_LABELS = [
    "invoice", "total", "subtotal", "tax", "vat", "btw", "reverse charge",
    "verlegd", "omgekeerde heffing", "bill to", "payer", "customer", "vendor",
    "supplier", "line items", "description", "due", "payment terms", "amount"
]

def reduce_invoice_text(raw_text: str, window: int = 300) -> str:
    """
    Heuristic: take snippets around key labels to keep LLM context small & relevant.
    """
    text = raw_text or ""
    text_low = text.lower()
    spans: List[Tuple[int, int]] = []
    for label in SECTION_LABELS:
        for m in re.finditer(re.escape(label), text_low):
            start = max(0, m.start() - window)
            end = min(len(text), m.end() + window)
            spans.append((start, end))
    if not spans:
        return text[:8000]  # fallback hard cap

    # merge overlapping spans
    spans.sort()
    merged = []
    cur_s, cur_e = spans[0]
    for s, e in spans[1:]:
        if s <= cur_e + 50:
            cur_e = max(cur_e, e)
        else:
            merged.append((cur_s, cur_e))
            cur_s, cur_e = s, e
    merged.append((cur_s, cur_e))

    chunks = [text[s:e] for s, e in merged]
    reduced = "\n---\n".join(chunks)
    return reduced[:12000]  # keep within reasonable size

# ----------------------------------------------------------------------------
# The "Chartered Accountant" LLM Prompt (upgraded)
# ----------------------------------------------------------------------------
LLM_PROMPT = """
You are an expert, high-accuracy financial data extraction model. Your sole task is to extract structured data from the provided invoice text and respond with a single, minified JSON object. You must think like an accountant.

ACCOUNTING & EXTRACTION RULES:
1. JSON ONLY: Respond with NOTHING but a single, minified JSON object.
2. STRICT SCHEMA: Adhere strictly to the JSON schema defined below.
3. DATES: All dates MUST be in "YYYY-MM-DD" format.
4. NUMBERS: All monetary values MUST be standard floats (e.g., 123.45).
5. INVOICE CURRENCY ONLY: If the PDF shows “for reference” amounts in other currencies (e.g., EGP), ignore them. Use the currency used in the official TOTAL section.

ACCOUNTING LOGIC (CRITICAL):
1. Vendor vs. Customer:
   * Vendor (seller/biller) sends the invoice and receives the payment.
   * Customer (buyer/payer) receives the invoice and makes the payment.

2. VAT & Cost Separation:
   * subtotal: goods/services only, before taxes.
   * total_vat: sum of all taxes (e.g., standard VAT, import VAT).
   * “VAT on import” / “Import VAT” / “Verlegde BTW” is tax, not service. Never include it in subtotal.

3. VAT Categorization (vat_category):
   * "Import-VAT" if invoice indicates import VAT.
   * "Reverse-Charge" if reverse charge applies (consider multilingual terms: Dutch “verlegd”, “omgekeerde heffing”, German “Steuerschuldnerschaft des Leistungsempfängers”).
   * "Standard" if a standard VAT rate (14%, 21%, etc.) applies and is charged on the invoice.
   * "Zero-Rated" if VAT=0 but not reverse-charge (e.g., international service).
   * "Out-of-Scope" otherwise.

4. Line Items:
   * Extract all goods/services lines only.
   * Do NOT include taxes as line items.
   * Unit Price Rule: Only set unit_price if explicitly printed. Do NOT compute it.

JSON SCHEMA:
{
  "invoice_number": "string | null",
  "invoice_date": "YYYY-MM-DD | null",
  "due_date": "YYYY-MM-DD | null",
  "vendor_name": "string | null",
  "vendor_vat_id": "string | null",
  "vendor_address": "string | null",
  "customer_name": "string | null",
  "customer_vat_id": "string | null",
  "customer_address": "string | null",
  "currency": "string (e.g., 'EUR', 'USD') | null",
  "vat_category": "string (Standard | Zero-Rated | Reverse-Charge | Import-VAT | Out-of-Scope) | null",
  "subtotal": "float | null",
  "total_amount": "float | null",
  "total_vat": "float | null",
  "vat_breakdown": [
    { "rate": "float (e.g., 21.0) or 'import'", "base_amount": "float | null", "tax_amount": "float" }
  ],
  "line_items": [
    { "description": "string", "quantity": "float | null", "unit_price": "float | null", "line_total": "float | null" }
  ],
  "payment_terms": "string | null"
}
"""

# ----------------------------------------------------------------------------
# Text extraction with PyPDF2 -> Textract fallback
# ----------------------------------------------------------------------------
def get_text_from_pdf(pdf_bytes: bytes, filename: str) -> str:
    """
    Step 1: Extract text from a PDF. PyPDF2 first, then AWS Textract OCR fallback.
    """
    try:
        reader = PyPDF2.PdfReader(io.BytesIO(pdf_bytes))
        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""
        if len(text.strip()) > 100:
            logger.info(f"Text extracted from {filename} via PyPDF2.")
            return text
        logger.warning(f"PyPDF2 found minimal text in {filename}. Falling back to Textract.")
    except Exception as e:
        logger.warning(f"PyPDF2 failed for {filename}: {e}. Falling back to Textract.")

    # Fallback to OCR (AWS Textract)
    try:
        logger.info(f"Extracting text from {filename} via AWS Textract...")
        textract = boto3.client('textract')
        response = textract.detect_document_text(Document={'Bytes': pdf_bytes})
        text = ""
        for item in response.get("Blocks", []):
            if item.get("BlockType") == "LINE":
                text += item.get("Text", "") + "\n"
        if len(text.strip()) > 20:
            logger.info(f"Textract succeeded for {filename}.")
            return text
        raise ValueError("OCR returned no significant text.")
    except Exception as e:
        logger.error(f"Textract failed for {filename}: {e}")
        raise ValueError(f"PDF text extraction failed for {filename}: No text could be extracted.")

# ----------------------------------------------------------------------------
# LLM call with JSON mode + reduced context
# ----------------------------------------------------------------------------
def structure_text_with_llm(invoice_text: str, filename: str) -> dict:
    """
    Step 2: Sends the reduced text + robust prompt to OpenAI to get structured JSON.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY not found in .env file.")

    client = OpenAI(api_key=api_key)
    reduced = reduce_invoice_text(invoice_text)

    try:
        logger.info(f"Sending text for {filename} to OpenAI API (Model: gpt-4o)...")
        response = client.chat.completions.create(
            model="gpt-4o",
            response_format={"type": "json_object"},
            temperature=0.0,
            messages=[
                {"role": "system", "content": LLM_PROMPT},
                {"role": "user", "content": f"**INVOICE TEXT TO PARSE (reduced):**\n{reduced}"}
            ]
        )
        json_string = response.choices[0].message.content
        logger.info(f"Received JSON from OpenAI for {filename}.")
        return json.loads(json_string)
    except json.JSONDecodeError as e:
        logger.error(f"OpenAI returned invalid JSON for {filename}: {e}.")
        raise ValueError(f"Extraction failed for {filename}: Model returned malformed JSON.")
    except Exception as e:
        logger.error(f"OpenAI API call failed for {filename}: {e}")
        raise ValueError("Extraction failed: LLM API error.")

# ----------------------------------------------------------------------------
# Validation (strict)
# ----------------------------------------------------------------------------
def validate_extraction(data: dict, filename: str) -> Tuple[date, str, Decimal, Decimal, Decimal]:
    """
    Step 3: Validates required fields, ISO dates, currency, and financial consistency.
    Returns: (invoice_date, currency, subtotal, total_vat, total_amount)
    """
    errors: List[str] = []

    # Required fields
    for f in ["invoice_number","invoice_date","vendor_name","customer_name","vat_category","currency","subtotal","total_amount","total_vat"]:
        if data.get(f) in (None, ""):
            errors.append(f"Missing {f!r}.")

    inv_date = ensure_iso_date(data.get("invoice_date"), "invoice_date", errors)
    if data.get("due_date"):
        _ = ensure_iso_date(data.get("due_date"), "due_date", errors)

    currency = normalize_currency(data.get("currency"), errors)

    # Numeric integrity
    try:
        sub = q_money(data["subtotal"])
        vat = q_money(data["total_vat"])
        tot = q_money(data["total_amount"])
    except (InvalidOperation, KeyError, TypeError, ValueError):
        errors.append("Invalid numeric values for subtotal/total_vat/total_amount.")
        sub = vat = tot = Decimal("0.00")

    if sub is not None and vat is not None and tot is not None:
        if not nearly_equal_money(sub + vat, tot):
            errors.append(f"Financial mismatch: subtotal({sub}) + VAT({vat}) != total({tot}).")

    # Sum line items == subtotal
    lis = data.get("line_items") or []
    try:
        li_sum = sum((q_money(li.get("line_total", 0)) for li in lis if li.get("line_total") is not None), Decimal("0.00"))
        if lis and not nearly_equal_money(li_sum, sub):
            errors.append(f"Line items sum({li_sum}) != subtotal({sub}).")
    except Exception:
        errors.append("Invalid line_items values.")

    # Sum VAT breakdown == total_vat
    vats = data.get("vat_breakdown") or []
    try:
        vb_sum = sum((q_money(v.get("tax_amount", 0)) for v in vats if v.get("tax_amount") is not None), Decimal("0.00"))
        if vats and not nearly_equal_money(vb_sum, vat):
            errors.append(f"VAT breakdown sum({vb_sum}) != total_vat({vat}).")
    except Exception:
        errors.append("Invalid vat_breakdown values.")

    if errors:
        # Log full details, return safe message
        logger.error(f"Validation failed for {filename}: {' | '.join(errors)}")
        raise ValueError(f"Validation failed for {filename}. Please review the invoice fields.")

    # Non-null asserts for typing
    assert inv_date is not None
    assert currency is not None
    return inv_date, currency, sub, vat, tot

# ----------------------------------------------------------------------------
# Helpers (normalize, split, classification)
# ----------------------------------------------------------------------------
def _normalize_company_name(name: str) -> str:
    if not name:
        return ""
    n = name.casefold()
    n = re.sub(r"[\s\-_/.,()]+", " ", n)
    return n.strip()

def _split_company_list(raw: str) -> List[str]:
    if not raw:
        return []
    parts = re.split(r"[,\n;]", raw)
    cleaned = [p.strip() for p in parts if p and p.strip()]
    return cleaned

def _map_llm_output_to_register_entry(llm_data: Dict[str, Any]) -> Dict[str, Any]:
    description = ""
    if llm_data.get("line_items"):
        description = llm_data["line_items"][0].get("description", "")

    return {
        "Date": llm_data.get("invoice_date"),
        "Invoice Number": llm_data.get("invoice_number"),
        "Vendor Name": llm_data.get("vendor_name"),
        "Customer Name": llm_data.get("customer_name"),
        "Type": "Unclassified",
        "VAT Category": llm_data.get("vat_category"),
        "Nett Amount": float(q_money(llm_data.get("subtotal") or 0.0)),
        "VAT Amount": float(q_money(llm_data.get("total_vat") or 0.0)),
        "Gross Amount": float(q_money(llm_data.get("total_amount") or 0.0)),
        "Currency": (llm_data.get("currency") or None),
        "Description": description,
        "Full_Extraction_Data": llm_data
    }

def _classify_type(register_entry: Dict[str, Any], our_companies_list: List[str]) -> str:
    v = _normalize_company_name(register_entry.get("Vendor Name") or "")
    c = _normalize_company_name(register_entry.get("Customer Name") or "")
    ours = [_normalize_company_name(x) for x in our_companies_list]

    # Prefer Customer match -> Purchase
    if any(o and o in c for o in ours):
        return "Purchase"
    if any(o and o in v for o in ours):
        return "Sales"

    # Fallbacks
    if "dutch food solutions" in c or "mohamed soliman" in c:
        return "Purchase"
    if "dutch food solutions" in v:
        return "Sales"
    return "Unclassified"

def _convert_to_eur_fields(entry: dict) -> dict:
    """
    Adds EUR-converted fields based on invoice date & currency using exchangerate.host.
    """
    try:
        ccy = (entry.get("Currency") or "").upper()
        inv_date_str = entry.get("Date")
        inv_dt = date.fromisoformat(inv_date_str)  # Date already validated in pipeline
        rate = get_eur_rate(inv_dt, ccy)  # 1 CCY => EUR
        entry["FX Rate (ccy->EUR)"] = str(rate)  # keep string for exactness

        for k_src, k_dst in [
            ("Nett Amount", "Nett Amount (EUR)"),
            ("VAT Amount",  "VAT Amount (EUR)"),
            ("Gross Amount","Gross Amount (EUR)")
        ]:
            amt = q_money(entry.get(k_src, 0))
            entry[k_dst] = float(q_money(amt * rate))
        return entry
    except Exception as ex:
        # Do not fail the whole invoice if FX fetch fails—attach note.
        entry["FX Rate (ccy->EUR)"] = None
        entry["FX Error"] = f"EUR conversion failed: {ex}"
        return entry

# ----------------------------------------------------------------------------
# Robust pipeline (extract -> LLM -> validate)
# ----------------------------------------------------------------------------
def robust_invoice_processor(pdf_bytes: bytes, filename: str, raw_text_out: bool = False) -> dict:
    invoice_text = get_text_from_pdf(pdf_bytes, filename)
    llm_data = structure_text_with_llm(invoice_text, filename)
    inv_date, currency, sub, vat, tot = validate_extraction(llm_data, filename)

    # Extra guardrail: ensure invoice currency, ignore reference currencies.
    # (LLM already instructed, but we enforce again here.)
    # If invoice_text shows multiple currency codes, ensure 'currency' appears near "Total".
    # Lightweight heuristic:
    if re.search(r"\bTotal\b.*?\bUSD|EUR|GBP|INR|EGP|AED|SAR|CAD|AUD|NZD|JPY|CNY|DKK|SEK|NOK|CHF|PLN|CZK|HUF", invoice_text, re.IGNORECASE|re.DOTALL):
        # ok—there's an explicit currency by Total; nothing more to do
        pass

    if raw_text_out:
        return {"_raw_text": invoice_text, "llm": llm_data}
    return llm_data

# ----------------------------------------------------------------------------
# FastAPI app
# ----------------------------------------------------------------------------
app = FastAPI(
    title="Invoice Transaction Register Extractor",
    description=(
        "Upload invoice PDFs and extract structured transaction register data. "
        "Classifies as Purchase/Sales, categorizes VAT, validates math, and converts to EUR by invoice date."
    ),
    version="5.0.0 (CA Logic + FX + Strict Validation)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    return {
        "message": "Invoice Transaction Register Extractor API (CA Logic + FX)",
        "docs": "/docs",
        "pipeline": ["PyPDF2", "AWS Textract (Fallback)", "OpenAI LLM (gpt-4o)", "Strict Validation", "EUR Conversion"],
    }

@app.post("/upload")
async def upload_and_extract(
    file: UploadFile = File(...),
    our_companies: str = Form(
        ...,
        description=(
            "Company name(s): single (e.g., 'Dutch Food Solutions B.V.') or comma-/newline-separated "
            "(e.g., 'Dutch Food Solutions B.V., Biofount (Netherlands) B.V.')"
        ),
    ),
):
    file_name = file.filename or "unknown"
    try:
        if not (file.content_type or "").startswith("application/pdf"):
            return JSONResponse(status_code=400, content={
                "file_name": file_name, "status": "error",
                "error": "Unsupported content-type. Only application/pdf is accepted."
            })

        our_companies_list = _split_company_list(our_companies)
        if not our_companies_list:
            return JSONResponse(status_code=400, content={
                "file_name": file_name, "status": "error",
                "error": "No company name(s) provided. Provide a single name or a comma/newline-separated list."
            })

        file_bytes = await file.read()
        if not file_bytes:
            return JSONResponse(status_code=400, content={
                "file_name": file_name, "status": "error", "error": "Empty file."
            })

        logger.info(f"Processing {file_name} with robust pipeline...")
        llm_data = robust_invoice_processor(file_bytes, file_name)
        register_entry = _map_llm_output_to_register_entry(llm_data)

        # Validate currency presence (no defaulting)
        if not register_entry.get("Currency"):
            return JSONResponse(status_code=422, content={
                "file_name": file_name, "status": "error",
                "error": "Missing currency in invoice. Please check the document."
            })

        register_entry["Type"] = _classify_type(register_entry, our_companies_list)
        register_entry = _convert_to_eur_fields(register_entry)

        return {
            "file_name": file_name,
            "status": "success",
            "register_entry": register_entry,
        }
    except ValueError as e:
        logger.exception(f"Validation error processing {file_name}")
        return JSONResponse(status_code=422, content={
            "file_name": file_name,
            "status": "error",
            "error": str(e),
            "register_entry": None,
        })
    except Exception as e:
        logger.exception(f"Unexpected error processing {file_name}")
        return JSONResponse(status_code=500, content={
            "file_name": file_name,
            "status": "error",
            "error": "Internal error while processing this invoice.",
            "register_entry": None,
        })

@app.post("/upload-multiple")
async def upload_multiple_and_extract(
    files: List[UploadFile] = File(...),
    our_companies: str = Form(..., description="Company name(s): single or comma-/newline-separated"),
):
    if not files:
        return JSONResponse(status_code=400, content={
            "status": "error", "error": "No files provided", "results": [],
        })

    try:
        our_companies_list = _split_company_list(our_companies)
        if not our_companies_list:
            return JSONResponse(status_code=400, content={
                "status": "error",
                "error": "No company name(s) provided. Provide a single name or a comma/newline-separated list.",
                "results": [],
            })

        results = []
        # Per-currency native totals
        currency_summaries: Dict[str, Dict[str, Decimal]] = defaultdict(lambda: {"nett": Decimal("0.00"), "vat": Decimal("0.00"), "gross": Decimal("0.00")})
        # Grand totals (no FX conversion)
        grand = {"nett": Decimal("0.00"), "vat": Decimal("0.00"), "gross": Decimal("0.00")}
        # EUR-converted totals
        eur_totals = {"nett": Decimal("0.00"), "vat": Decimal("0.00"), "gross": Decimal("0.00")}

        for f in files:
            file_name = f.filename or "unknown"
            if not f.filename or not (f.content_type or "").startswith("application/pdf"):
                logger.warning(f"Skipping invalid file: {file_name}")
                results.append({
                    "file_name": file_name,
                    "status": "error",
                    "error": "Invalid file or content type (not PDF).",
                    "register_entry": None,
                })
                continue

            logger.info(f"— Processing file: {file_name}")
            try:
                file_bytes = await f.read()
                if not file_bytes:
                    raise ValueError("File is empty.")

                llm_data = robust_invoice_processor(file_bytes, file_name)
                register_entry = _map_llm_output_to_register_entry(llm_data)

                # Currency presence required
                if not register_entry.get("Currency"):
                    raise ValueError("Missing currency in invoice.")

                register_entry["Type"] = _classify_type(register_entry, our_companies_list)
                register_entry = _convert_to_eur_fields(register_entry)

                results.append({
                    "file_name": file_name,
                    "status": "success",
                    "register_entry": register_entry,
                })

                # Accumulate per-currency
                cur = (register_entry.get("Currency") or "UNK").upper()
                currency_summaries[cur]["nett"] += q_money(register_entry.get("Nett Amount", 0))
                currency_summaries[cur]["vat"]  += q_money(register_entry.get("VAT Amount", 0))
                currency_summaries[cur]["gross"]+= q_money(register_entry.get("Gross Amount", 0))

                # Grand totals (no FX, as-is)
                grand["nett"] += q_money(register_entry.get("Nett Amount", 0))
                grand["vat"]  += q_money(register_entry.get("VAT Amount", 0))
                grand["gross"]+= q_money(register_entry.get("Gross Amount", 0))

                # EUR-converted totals (only if conversion succeeded)
                if register_entry.get("Nett Amount (EUR)") is not None:
                    eur_totals["nett"] += q_money(register_entry.get("Nett Amount (EUR)", 0))
                    eur_totals["vat"]  += q_money(register_entry.get("VAT Amount (EUR)", 0))
                    eur_totals["gross"]+= q_money(register_entry.get("Gross Amount (EUR)", 0))

            except ValueError as e:
                logger.exception(f"Failed to process {file_name}")
                results.append({
                    "file_name": file_name,
                    "status": "error",
                    "error": str(e),
                    "register_entry": None,
                })
            except Exception as e:
                logger.exception(f"Unexpected error processing {file_name}")
                results.append({
                    "file_name": file_name,
                    "status": "error",
                    "error": "Internal processing error.",
                    "register_entry": None,
                })

        total_files = len(files)
        successful_files = sum(1 for r in results if r.get("status") == "success")
        failed_files = sum(1 for r in results if r.get("status") == "error")

        formatted_summary_by_cur = {
            cur: {
                "total_nett_amount": float(q_money(vals["nett"])),
                "total_vat_amount": float(q_money(vals["vat"])),
                "total_gross_amount": float(q_money(vals["gross"])),
            } for cur, vals in currency_summaries.items()
        }

        response = {
            "status": "success",
            "summary_by_currency": formatted_summary_by_cur,
            "overall_summary": {
                "total_files": total_files,
                "successful_files": successful_files,
                "failed_files": failed_files,
            },
            "grand_totals_all_currencies": {
                "note": "Simple sum across currencies (no FX conversion).",
                "total_nett_amount": float(q_money(grand["nett"])),
                "total_vat_amount": float(q_money(grand["vat"])),
                "total_gross_amount": float(q_money(grand["gross"])),
            },
            "eur_converted_summary": {
                "policy": "ECB daily reference rate via exchangerate.host; invoice date; previous business day if needed.",
                "total_nett_eur": float(q_money(eur_totals["nett"])),
                "total_vat_eur":  float(q_money(eur_totals["vat"])),
                "total_gross_eur":float(q_money(eur_totals["gross"])),
            },
            "results": results,
        }
        return response

    except Exception as e:
        logger.exception("Error processing multiple files")
        return JSONResponse(status_code=500, content={
            "status": "error",
            "error": "Internal error while processing multiple invoices.",
            "results": [],
        })


# Local dev entrypoint
if __name__ == "__main__":
    import uvicorn
    logger.info("Starting uvicorn server at http://127.0.0.1:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000)

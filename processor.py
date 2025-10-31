import os
import boto3
from dotenv import load_dotenv
from io import BytesIO, StringIO
import pdfplumber
import json
import re
import csv
import pandas as pd
from datetime import datetime
from openai import OpenAI

# Load environment variables from .env file
load_dotenv()

# Initialize AWS Textract client
try:
    textract_client = boto3.client('textract', region_name=os.getenv('AWS_DEFAULT_REGION', 'us-east-1'))
    TEXTRACT_AVAILABLE = True
except Exception as e:
    print(f"⚠️  AWS Textract not available: {e}")
    TEXTRACT_AVAILABLE = False
    textract_client = None

# Initialize OpenAI client
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
if OPENAI_API_KEY:
    openai_client = OpenAI(api_key=OPENAI_API_KEY)
    OPENAI_AVAILABLE = True
else:
    print("⚠️  OPENAI_API_KEY not found. LLM extraction will not work.")
    OPENAI_AVAILABLE = False
    openai_client = None

# ==============================================================================
# 1. PRIMARY EXTRACTION FUNCTION
# ==============================================================================

def extract_transactions_from_file(file_content, file_extension):
    """
    Unified entry point for extracting transactions from PDF or CSV files.
    """
    file_extension = file_extension.lower()
    
    if file_extension == 'pdf':
        print("📄 Processing as PDF file...")
        # 1. Extract layout-preserved text
        raw_text = extract_text_from_pdf_with_layout(file_content)
        if not raw_text:
            raise Exception("No text could be extracted from the PDF")
        
        # 2. Send to LLM
        if OPENAI_AVAILABLE:
            print("🤖 Sending layout-preserved text to LLM...")
            return extract_with_llm(raw_text)
        else:
            raise Exception("OpenAI API key not found. Cannot process PDF.")
    
    elif file_extension == 'csv':
        print("📊 Processing as CSV file...")
        return extract_transactions_from_csv(file_content)
    
    else:
        raise Exception(f"Unsupported file format: {file_extension}. Supported formats: PDF, CSV")

# ==============================================================================
# 2. PDF TEXT EXTRACTION (THE KEY FIX)
# ==============================================================================

def extract_text_from_pdf_with_layout(pdf_bytes):
    """
    This is the most important function. It uses pdfplumber with `layout=True`
    to preserve the horizontal structure of the PDF, which is critical
    for the LLM to understand the table.
    """
    
    # We no longer try Textract, as pdfplumber(layout=True) + GPT-4o
    # is more robust for these varied, complex formats.
    
    try:
        print("🔍 Extracting text with pdfplumber (layout=True)...")
        full_text = ""
        
        with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
            for i, page in enumerate(pdf.pages):
                # THIS IS THE FIX: layout=True
                # It keeps text in its original horizontal alignment.
                page_text = page.extract_text(layout=True)
                
                if page_text:
                    full_text += f"\n--- Page {i+1} ---\n"
                    full_text += page_text
        
        if full_text.strip():
            print(f"✅ Extracted {len(full_text)} characters using pdfplumber (layout=True)")
            return full_text.strip()
        else:
            raise Exception("No text could be extracted from the PDF")
            
    except Exception as e:
        error_msg = f"PDF text extraction failed: {str(e)}"
        print(f"❌ {error_msg}")
        raise Exception(error_msg)

# ==============================================================================
# 3. LLM EXTRACTION (THE BRAIN)
# ==============================================================================

def extract_with_llm(raw_text):
    """
    Use LLM to extract transactions.
    The prompt is designed to read the layout-preserved text.
    """
    # This prompt is highly tuned to read text with horizontal layout.
    prompt = """You are a FINANCIAL DATA EXTRACTION EXPERT. Your task is to extract EVERY SINGLE transaction from this bank statement with 100% ACCURACY.

The text provided preserves the original PDF layout. This means text on the same horizontal line (e.g., date, description, amount) will appear on the same line in the text.

🎯 YOUR PRIMARY TASK:
Read the text line by line. Each line or block of lines that forms a horizontal "row" is one transaction. Extract:
1. DATE (e.g., "02 Oct 2024", "31 Jul 25")
2. DESCRIPTION (complete transaction details, combine multi-line descriptions)
3. REFERENCE ID (Transaction ID, UUID, or "Transaction: ...")
4. PAID IN / INCOMING (money received, must be a positive number)
5. PAID OUT / OUTGOING (money sent, must be a positive number)
6. BALANCE (account balance after this transaction)
7. CURRENCY (e.g., "EUR", "GBP")

⚠️ CRITICAL EXTRACTION RULES:

1.  **READ HORIZONTALLY**: Data for one transaction is on the same horizontal line or in a tight vertical block.
    -   **Wise Format Example:**
        `2 October 2024 EUR Assets service fee. Transaction: ACCRUAL... -1.04 7,280.89`
        -   date: "02 Oct 2024"
        -   description: "EUR Assets service fee. Transaction: ACCRUAL..."
        -   paid_out: 1.04 (from -1.04)
        -   balance: 7280.89
    
    -   **3S Money Format Example:**
        `03 Aug 25 FX SELL 620.00 EUR FOR 535.23 GBP... -620.00 145,154.59 EUR`
        -   date: "03 Aug 2025"
        -   description: "FX SELL 620.00 EUR FOR 535.23 GBP..."
        -   paid_out: 620.00 (from -620.00)
        -   balance: 145154.59
        
    -   **3S Money Multi-line Example:**
        `01 Aug 25 DANONE FINANCE INTERNATIONAL;`
        `FR7630004013280001167822304; ...`
        `2300891d-8389-8dc6-e9d9-34c2bb6a... 87,780.00 145,774.59 EUR`
        -   date: "01 Aug 2025"
        -   description: "DANONE FINANCE INTERNATIONAL; FR7630004013280001167822304; ... 2300891d-8389-8dc6-e9d9-34c2bb6a..."
        -   paid_in: 87780.00
        -   balance: 145774.59

2.  **AMOUNTS**:
    -   If an amount is negative (e.g., `-1.04` or `-620.00`), it is ALWAYS `paid_out`. Record it as a positive number (e.g., `1.04`).
    -   If an amount is positive and in an "Incoming" or "Paid in" context, it is `paid_in`.
    -   The largest amount on a line, especially at the end, is usually the `balance`.
    -   Handle both `.` and `,` as decimal separators. `1.234,56` is `1234.56`. `1,234.56` is `1234.56`.

3.  **ACCURACY**:
    -   Extract EXACTLY what you see. DO NOT invent or guess values.
    -   If a field is missing, use `null`.
    -   Extract COMPLETE descriptions.
    -   Extract EVERY transaction. Do not skip any.

✅ OUTPUT FORMAT (JSON object with transactions array):
{{
  "transactions": [
    {{
      "date": "DD MMM YYYY" (format like "02 Oct 2024"),
      "description": "COMPLETE transaction description",
      "reference_id": "Transaction ID, Reference number, or UUID",
      "account_name": null,
      "counterparty": "Name of person/company if identifiable",
      "iban_or_account": "IBAN or account number if present",
      "bic_or_swift": "BIC/SWIFT code if present",
      "paid_in": 0.00,
      "paid_out": 0.00,
      "balance": 0.00,
      "currency": "EUR",
      "transaction_type": "Deposit / Withdrawal / Transfer / Fee / FX / Other"
    }}
  ]
}}

📄 BANK STATEMENT RAW TEXT (Layout-Preserved):
{raw_text}

Return ONLY a valid JSON object with the "transactions" key.
"""

    try:
        response = openai_client.chat.completions.create(
            model="gpt-4o",  # Use the best model
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise financial data extractor. You will receive text with its PDF layout preserved. Read horizontally to match descriptions to their amounts on the same line. Extract all fields with 100% accuracy. Convert negative outgoing amounts to positive 'paid_out' values. Return ONLY a valid JSON object with a 'transactions' key."
                },
                {
                "role": "user",
                    "content": prompt.format(raw_text=raw_text)
                }
            ],
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        
        result = response.choices[0].message.content.strip()
        
        # Parse JSON
        parsed = json.loads(result)
        transactions = parsed.get("transactions", [])
        
        if not transactions:
            return []

        # Post-process to normalize data (this is safe)
        validated = []
        for txn in transactions:
            if isinstance(txn, dict):
                cleaned = normalize_transaction(txn)
                if cleaned:  # Only add valid transactions
                    validated.append(cleaned)
            
        return validated
            
    except Exception as e:
        print(f"❌ LLM error: {e}")
        raise

# ==============================================================================
# 4. CSV PARSING (Unchanged, already good)
# ==============================================================================

def extract_transactions_from_csv(csv_bytes):
    try:
        encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
        csv_text = None
        for encoding in encodings:
            try:
                csv_text = csv_bytes.decode(encoding)
                break
            except:
                continue
        if not csv_text:
            raise Exception("Could not decode CSV file")
        
        delimiters = [',', ';', '\t', '|']
        delimiter = ','
        sample = csv_text[:1000]
        for d in delimiters:
            if sample.count(d) > sample.count(delimiter):
                delimiter = d
        print(f"📊 Detected CSV delimiter: {repr(delimiter)}")
        
        csv_io = StringIO(csv_text)
        df = pd.read_csv(csv_io, delimiter=delimiter, skipinitialspace=True, on_bad_lines='skip')
        print(f"📊 CSV has {len(df)} rows and {len(df.columns)} columns")
        
        column_map = detect_csv_columns(df)
        print(f"📊 Detected column mapping: {column_map}")
        
        transactions = []
        for idx, row in df.iterrows():
            transaction = parse_csv_row(row, column_map)
            if transaction:
                transactions.append(transaction)
        
        print(f"✅ Extracted {len(transactions)} transactions from CSV")
        return transactions
        
    except Exception as e:
        print(f"❌ CSV extraction error: {e}")
        raise Exception(f"Failed to extract transactions from CSV: {str(e)}")

def detect_csv_columns(df):
    column_map = {}
    columns_lower = [str(col).lower().strip() for col in df.columns]
    
    # Date
    date_keywords = ['date', 'transaction date', 'value date', 'datum', 'posted date']
    for keyword in date_keywords:
        for i, col in enumerate(columns_lower):
            if keyword in col:
                column_map['date'] = df.columns[i]
                break
        if 'date' in column_map: break
    
    # Description
    desc_keywords = ['description', 'details', 'narrative', 'reference', 'memo', 'particulars']
    for keyword in desc_keywords:
        for i, col in enumerate(columns_lower):
            if keyword in col:
                column_map['description'] = df.columns[i]
                break
        if 'description' in column_map: break

    # Debit/Paid Out
    debit_keywords = ['debit', 'withdrawal', 'paid out', 'out', 'withdrawn', 'spent']
    for keyword in debit_keywords:
        for i, col in enumerate(columns_lower):
            if keyword in col:
                column_map['paid_out'] = df.columns[i]
                break
        if 'paid_out' in column_map: break

    # Credit/Paid In
    credit_keywords = ['credit', 'deposit', 'paid in', 'in', 'received', 'income']
    for keyword in credit_keywords:
        for i, col in enumerate(columns_lower):
            if keyword in col:
                column_map['paid_in'] = df.columns[i]
                break
        if 'paid_in' in column_map: break

    # Single Amount Column
    amount_keywords = ['amount', 'value', 'sum', 'betrag']
    if 'paid_out' not in column_map and 'paid_in' not in column_map:
        for keyword in amount_keywords:
            for i, col in enumerate(columns_lower):
                if keyword in col:
                    column_map['amount'] = df.columns[i]
                    break
            if 'amount' in column_map: break
    
    # Balance
    balance_keywords = ['balance', 'running balance', 'available balance', 'saldo']
    for keyword in balance_keywords:
        for i, col in enumerate(columns_lower):
            if keyword in col:
                column_map['balance'] = df.columns[i]
                break
        if 'balance' in column_map: break
            
    return column_map

def parse_csv_row(row, column_map):
    transaction = {}
    
    # Get values, defaulting to None
    date_val = row.get(column_map.get('date'))
    desc_val = row.get(column_map.get('description'))
    paid_in_val = row.get(column_map.get('paid_in'))
    paid_out_val = row.get(column_map.get('paid_out'))
    amount_val = row.get(column_map.get('amount'))
    balance_val = row.get(column_map.get('balance'))

    # Date
    transaction['date'] = format_date(date_val)
    
    # Description
    transaction['description'] = str(desc_val).strip() if pd.notna(desc_val) else ""
    
    # Amounts
    paid_in = parse_amount(paid_in_val)
    paid_out = parse_amount(paid_out_val)
    
    if paid_in == 0 and paid_out == 0 and pd.notna(amount_val):
        amount = parse_amount(amount_val)
        if amount < 0:
            paid_out = abs(amount)
        else:
            paid_in = amount
            
    transaction['paid_in'] = round(abs(paid_in), 2)
    transaction['paid_out'] = round(abs(paid_out), 2)
    
    # Balance
    transaction['balance'] = round(parse_amount(balance_val), 2) if pd.notna(balance_val) else None
    
    # Other fields
    transaction['currency'] = "EUR" # Default, can be improved
    transaction['transaction_type'] = determine_transaction_type(transaction['description'], paid_in, paid_out)
    
    # Add other fields from LLM-based extraction for consistency
    transaction['reference_id'] = extract_reference_id(transaction['description'])
    transaction['account_name'] = None
    transaction['counterparty'] = extract_counterparty(transaction['description'])
    transaction['iban_or_account'] = extract_iban(transaction['description'])
    transaction['bic_or_swift'] = extract_bic(transaction['description'])

    if transaction['date'] or transaction['description']:
        return transaction
    return None

# ==============================================================================
# 5. HELPER FUNCTIONS (Simplified and Safe)
# ==============================================================================

def normalize_transaction(txn):
    """
    This is a SAFE normalization function. It does NOT invent data.
    It just cleans and formats the data the LLM *already* found.
    """
    
    # Format Date
    date = format_date(txn.get("date"))
    if not date:
        # If no valid date, it's probably not a real transaction
        return None
        
    description = str(txn.get("description", "")).strip()
    
    # Format amounts
    paid_in = parse_amount(txn.get("paid_in"))
    paid_out = parse_amount(txn.get("paid_out"))
    balance = parse_amount(txn.get("balance"))

    # Return the cleaned transaction
    return {
        "date": date,
        "description": description[:500],
        "reference_id": str(txn.get("reference_id", "")).strip() or None,
        "account_name": None,
        "counterparty": str(txn.get("counterparty", "")).strip()[:100] or None,
        "iban_or_account": str(txn.get("iban_or_account", "")).strip() or None,
        "bic_or_swift": str(txn.get("bic_or_swift", "")).strip() or None,
        "paid_in": round(abs(paid_in), 2),
        "paid_out": round(abs(paid_out), 2),
        "balance": round(balance, 2) if balance is not None else None,
        "currency": str(txn.get("currency", "EUR")).strip().upper() or "EUR",
        "transaction_type": txn.get("transaction_type", "Other")
    }

def parse_amount(amount_str):
    """
    Parse amount string to float, handling US and EU formats.
    Returns a signed float (e.g., -123.45 or 123.45)
    """
    if amount_str is None or amount_str == "":
        return 0.0
    
    amount_str = str(amount_str).strip().replace(" ", "")
    
    # European format (e.g., 1.234,56)
    if amount_str.count('.') > 0 and amount_str.count(',') == 1:
        if amount_str.find('.') < amount_str.find(','):
             amount_str = amount_str.replace(".", "").replace(",", ".")
        else:
             amount_str = amount_str.replace(",", "")
    # European format with no thousands (e.g., 123,45)
    elif amount_str.count(',') == 1 and "." not in amount_str:
        amount_str = amount_str.replace(",", ".")
    # Standard US/UK format (e.g., 1,234.56)
    elif amount_str.count(',') > 0:
        amount_str = amount_str.replace(",", "")
    
    try:
        return float(re.sub(r"[^0-9.-]", "", amount_str))
    except (ValueError, TypeError):
        return 0.0

def format_date(date_str):
    """Format date string to DD MMM YYYY, handling multiple formats"""
    if not date_str or not isinstance(date_str, str):
        return None
    
    date_str = str(date_str).strip()
    
    # Priority for "DD Mon YYYY" or "DD Mon YY"
    date_patterns = [
        r'(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})', # 03 Aug 2025 or 02 Jan 25
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})', # 10/07/2025
        r'(\d{4}[-]\d{2}[-]\d{2})' # 2025-07-10
    ]
    
    actual_date = None
    for pattern in date_patterns:
        match = re.search(pattern, date_str, re.IGNORECASE)
        if match:
            actual_date = match.group(1)
            break
            
    if not actual_date:
        return None

    # Try to parse and reformat
    formats_to_try = [
        "%d %b %Y", "%d %B %Y", "%d %b %y", "%d %B %y",
        "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d",
        "%d/%m/%y", "%d-%m-%y"
    ]
    
    for fmt in formats_to_try:
        try:
            dt = datetime.strptime(actual_date, fmt)
            # Handle 2-digit year ambiguity
            if dt.year > datetime.now().year + 20:
                dt = dt.replace(year=dt.year - 100)
            elif dt.year < 70:
                dt = dt.replace(year=dt.year + 2000)
            return dt.strftime("%d %b %Y")
        except ValueError:
            continue
            
    return actual_date # Fallback

def extract_reference_id(text):
    if not text: return None
    uuid_match = re.search(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', text, re.IGNORECASE)
    if uuid_match:
        return uuid_match.group(0)
    trans_match = re.search(r'Transaction[:\s]+([\w-]+)', text, re.IGNORECASE)
    if trans_match:
        return trans_match.group(1)
    return None

def extract_counterparty(text):
    if not text: return None
    
    # Try "Paid to [Name]" or "Received from [Name]"
    patterns = [
        r'Paid\s+to\s+([^.\n]+?)(?:\.|Transaction|$)',
        r'Received\s+money\s+from\s+([^.\n]+?)(?:\.|with|Transaction|$)',
        r'Sent\s+money\s+to\s+([^.\n]+?)(?:\.|Transaction|$)'
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
            
    # Fallback: first part of description before a ;
    parts = re.split(r'[;,]', text)
    if parts:
        first_part = parts[0].strip()
        if len(first_part) > 3 and not first_part.isdigit() and not format_date(first_part):
            return first_part[:100]
    return None

def extract_iban(text):
    if not text: return None
    iban_match = re.search(r'\b([A-Z]{2}\d{2}[A-Z0-9]{4,30})\b', text)
    return iban_match.group(1) if iban_match else None

def extract_bic(text):
    if not text: return None
    bic_match = re.search(r'\b([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b', text)
    return bic_match.group(1) if bic_match else None

def determine_transaction_type(description, paid_in, paid_out):
    desc_upper = str(description).upper()
    if any(word in desc_upper for word in ['FX', 'EXCHANGE', 'CONVERSION']):
        return "FX"
    elif any(word in desc_upper for word in ['FEE', 'CHARGE', 'COMMISSION']):
        return "Fee"
    elif paid_in > 0:
        return "Deposit"
    elif paid_out > 0:
        return "Withdrawal"
    else:
        return "Other"
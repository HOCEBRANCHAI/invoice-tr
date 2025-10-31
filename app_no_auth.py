"""
VERSION WITHOUT JWT AUTHENTICATION
⚠️ WARNING: This removes all security. Use only for development/testing.
For production, keep JWT authentication enabled.
"""

from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from s3_utils import user_exists, get_user, save_user
from processor import upload_pdf_to_user_folder, process_data
from collections import defaultdict
from datetime import datetime
import boto3
import json
from processor import log_user_event
from processor import normalize_amount
from typing import List

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

# Initialize FastAPI
app = FastAPI()

# CORS Setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow React frontend (replace with actual domain for production)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# S3 Client
s3_client = boto3.client('s3')
bucket_name = 'vatanalysis'

# DEFAULT USERNAME - Change this if you want to use a specific user
DEFAULT_USERNAME = "default_user"

def try_parse_date(date_str):
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except:
            continue
    return None

# ==================== AUTH ROUTES (DISABLED) ====================
# Note: Signup/Login endpoints removed since we're not using authentication

# ==================== PDF UPLOAD ROUTE (NO AUTH) ====================

@app.post("/upload")
async def upload_pdf(files: List[UploadFile] = File(...)):
    """
    Upload PDFs without authentication.
    Uses DEFAULT_USERNAME for all uploads.
    """
    username = DEFAULT_USERNAME
    
    # ✅ Check how many PDFs already exist in user folder
    prefix = f"{username}/"
    existing_pdfs = s3_client.list_objects_v2(Bucket=bucket_name, Prefix=prefix)

    pdf_count = 0
    if "Contents" in existing_pdfs:
        for obj in existing_pdfs["Contents"]:
            if obj["Key"].endswith(".pdf"):
                pdf_count += 1

    # ✅ First check new files count
    if len(files) > 20:
        raise HTTPException(status_code=400, detail="❌ You can only select up to 20 files at a time.")

    # ✅ Then check total files count after upload
    if pdf_count + len(files) > 20:
        raise HTTPException(
            status_code=400,
            detail=f"❌ Uploading {len(files)} files would exceed your limit of 20 PDFs. You currently have {pdf_count} PDFs."
        )

    # ✅ Upload the files one by one
    for file in files:
        upload_pdf_to_user_folder(username, file)
        log_user_event(username, "PDF Uploaded", {"filename": file.filename})

    uploaded_files = [file.filename for file in files]

    return {
        "message": f"✅ Uploaded {len(files)} file(s) successfully.",
        "files_uploaded": uploaded_files
    }

# ==================== VAT PROCESSING ROUTE (NO AUTH) ====================

@app.post("/trigger")
async def trigger():
    """
    Trigger VAT analysis without authentication.
    Uses DEFAULT_USERNAME.
    """
    username = DEFAULT_USERNAME
    result = process_data(username)
    log_user_event(username, "Triggered VAT Analysis")
    return {"message": result}

# ==================== VAT SUMMARY ROUTE (NO AUTH) ====================

@app.get("/vat-summary")
async def get_vat_summary(year: str = ""):
    """
    Get VAT summary without authentication.
    Uses DEFAULT_USERNAME.
    """
    username = DEFAULT_USERNAME
    
    if not year:
        year = str(datetime.now().year)

    json_key = f"{username}/results/VATanalysis_{year}.json"
    try:
        obj = s3_client.get_object(Bucket=bucket_name, Key=json_key)
        data = json.loads(obj['Body'].read().decode('utf-8'))
    except s3_client.exceptions.NoSuchKey:
        return {
            "monthly_data": [], "total_vat": 0, "total_amount": 0, "transactions": []
        }

    monthly_vat = defaultdict(lambda: {"Domestic VAT": 0.0, "Intra-EU VAT": 0.0, "Import VAT": 0.0})
    total_vat = 0.0
    total_amt = 0.0
    transactions = []

    for invoice in data.get("invoices", []):
        dt = try_parse_date(invoice.get("date", ""))
        if not dt: continue
        month = dt.strftime("%b")
        vat = normalize_amount(invoice.get("vat_amount", "0"))
        total = normalize_amount(invoice.get("total_amount", "0"))
        monthly_vat[month]["Domestic VAT"] += vat
        total_vat += vat
        total_amt += total
        for tx in invoice.get("transactions", []):
            transactions.append({
                "invoice_no": invoice.get("invoice_no"),
                "date": invoice.get("date"),
                "description": tx.get("description"),
                "amount_pre_vat": tx.get("amount_pre_vat"),
                "vat_percentage": tx.get("vat_percentage"),
                "vat_category": tx.get("vat_category", "N/A"),
                "country": invoice.get("country", "N/A")
            })

    month_order = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                   'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    monthly_data = [{ "month": m, **monthly_vat[m] } for m in month_order if m in monthly_vat]

    return {
        "monthly_data": monthly_data,
        "total_vat": round(total_vat, 2),
        "total_amount": round(total_amt, 2),
        "transactions": transactions
    }

# ===================== transactions (NO AUTH)

@app.get("/transactions")
async def get_transactions(year: str = ""):
    """
    Get transactions without authentication.
    Uses DEFAULT_USERNAME.
    """
    username = DEFAULT_USERNAME

    if not year:
        year = str(datetime.now().year)

    json_key = f"{username}/results/VATanalysis_{year}.json"
    try:
        obj = s3_client.get_object(Bucket=bucket_name, Key=json_key)
        data = json.loads(obj['Body'].read().decode('utf-8'))
    except s3_client.exceptions.NoSuchKey:
        return {"transactions": []}

    transactions = []
    for invoice in data.get("invoices", []):
        for txn in invoice.get("transactions", []):
            transactions.append({
                "invoice_no": invoice.get("invoice_no"),
                "date": invoice.get("date"),
                "description": txn.get("description"),
                "amount_pre_vat": txn.get("amount_pre_vat"),
                "vat_percentage": txn.get("vat_percentage"),
                "vat_category": txn.get("vat_category", "N/A"),
                "country": invoice.get("country", "N/A")
            })

    return {"transactions": transactions}

# ===============================

@app.post("/logout")
async def logout(request: Request):
    """
    Logout endpoint (no-op without authentication).
    """
    return {"message": "Logged out (no authentication active)"}


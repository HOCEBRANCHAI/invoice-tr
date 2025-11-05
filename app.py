import logging
import os
import re
import json
import io
from typing import List, Dict, Any, Optional

# --- FastAPI Imports ---
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# --- PDF & OCR Imports ---
import PyPDF2
import boto3  # For AWS Textract (OCR)

# --- LLM Imports ---
# import google.generativeai as genai  # Example: Uncomment your LLM library

# --- Standard Imports ---
from dotenv import load_dotenv

load_dotenv()

# ----------------------------------------------------------------------------
# Logging Configuration
# ----------------------------------------------------------------------------
# Added proper logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# ----------------------------------------------------------------------------
# Robust LLM Prompt (The new "Processor")
# ----------------------------------------------------------------------------

LLM_PROMPT = """
You are an expert, high-accuracy financial data extraction model. Your sole task is to extract structured data from the provided invoice text and respond with a single, minified JSON object.

**CRITICAL RULES:**
1.  **JSON ONLY:** Respond with NOTHING but a single, minified JSON object. Do not add "Here is the JSON..." or any other text.
2.  **STRICT SCHEMA:** Adhere strictly to the JSON schema defined below.
3.  **ALL FIELDS:** Include all top-level keys from the schema, even if the value is `null`.
4.  **DATES:** All dates MUST be in "YYYY-MM-DD" format.
5.  **NUMBERS:** All monetary values MUST be a standard float (e.g., 123.45). Do not include currency symbols or commas.
6.  **VAT/TAX:** The `vat_breakdown` array is for summarizing tax rates. If the invoice shows multiple VAT rates, create an object for each.
7.  **LINE ITEMS:** Extract all individual line items. If no line items are obvious, create a single line item using the invoice's main description.
8.  **SANITY CHECK:** Before outputting, ensure that `subtotal` + the sum of `vat_breakdown.amount` is approximately equal to the `total_amount`.

**JSON SCHEMA TO FOLLOW:**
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
  "currency": "string (e.g., 'EUR', 'USD', 'EGP') | null",
  "subtotal": "float | null",
  "total_amount": "float | null",
  "total_vat": "float | null",
  "vat_breakdown": [
    {
      "rate": "float (e.g., 21.0, 14.0, 0.0)",
      "base_amount": "float (amount the tax is applied to)",
      "tax_amount": "float (the resulting tax amount)"
    }
  ],
  "line_items": [
    {
      "description": "string",
      "quantity": "float | null",
      "unit_price": "float | null",
      "line_total": "float | null"
    }
  ],
  "payment_terms": "string | null"
}
"""

# ----------------------------------------------------------------------------
# Robust Extraction Pipeline (Replaces processor.py)
# ----------------------------------------------------------------------------

def get_text_from_pdf(pdf_bytes: bytes, filename: str) -> str:
    """
    Step 1: Extracts text from a PDF.
    Tries fast/cheap PyPDF2 first. Falls back to AWS Textract (OCR) for scanned PDFs.
    """
    try:
        # 1. Try simple text extraction first
        reader = PyPDF2.PdfReader(io.BytesIO(pdf_bytes))
        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""
        
        # Check if we got a decent amount of text
        if len(text.strip()) > 100:
            logging.info(f"Successfully extracted text from {filename} using PyPDF2.")
            return text
            
        logging.warning(f"PyPDF2 found minimal text in {filename}. Falling back to OCR.")
            
    except Exception as e:
        logging.warning(f"PyPDF2 failed for {filename}: {e}. Falling back to OCR.")

    # 2. Fallback to OCR (AWS Textract)
    try:
        logging.info(f"Extracting text from {filename} using AWS Textract (OCR)...")
        # --- IMPORTANT ---
        # Ensure your AWS credentials (access key, secret key) and region
        # are configured (e.g., via environment variables or ~/.aws/credentials).
        # Boto3 will automatically find them.
        textract = boto3.client('textract') # Add region_name='your-region' if needed
        
        response = textract.detect_document_text(
            Document={'Bytes': pdf_bytes}
        )
        
        text = ""
        for item in response["Blocks"]:
            if item["BlockType"] == "LINE":
                text += item["Text"] + "\n"
        
        if len(text.strip()) > 20:
            logging.info(f"Successfully extracted text from {filename} using Textract.")
            return text
        else:
            raise ValueError("OCR returned no significant text.")
            
    except Exception as e:
        logging.error(f"AWS Textract (OCR) failed for {filename}: {e}")
        # This error instructs the user what happened
        raise ValueError(f"PDF text extraction failed for {filename}: No text could be extracted, even with OCR. Check file and AWS config.")

def structure_text_with_llm(invoice_text: str, filename: str) -> dict:
    """
    Step 2: Sends the text and the robust prompt to the LLM to get structured JSON.
    """
    full_prompt = f"{LLM_PROMPT}\n\n**INVOICE TEXT TO PARSE:**\n{invoice_text}"
    
    try:
        # === OpenAI API Integration ===
        from openai import OpenAI
        
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found in environment variables. Please set it in your .env file.")
        
        client = OpenAI(api_key=api_key)
        
        response = client.chat.completions.create(
            model="gpt-4o",  # or "gpt-4-turbo" for better performance
            messages=[
                {"role": "system", "content": "You are a financial data extraction expert. Return only valid JSON."},
                {"role": "user", "content": full_prompt}
            ],
            temperature=0.0,  # Deterministic output
            response_format={"type": "json_object"}  # Force JSON mode
        )
        
        json_string = response.choices[0].message.content.strip()

        
        # Clean up the response to get a pure JSON string
        cleaned_json_string = json_string.strip().lstrip("```json").rstrip("```")
        
        return json.loads(cleaned_json_string)

    except json.JSONDecodeError as e:
        logging.error(f"LLM returned invalid JSON for {filename}: {e}. Response text: {json_string}")
        raise ValueError(f"Extraction failed for {filename}: Model returned malformed JSON.")
    except Exception as e:
        logging.error(f"LLM call failed for {filename}: {e}")
        raise ValueError(f"Extraction failed for {filename}: LLM API error.")

def validate_extraction(data: dict, filename: str) -> None:
    """
    Step 3: Validates the extracted JSON for critical financial fields.
    Raises a ValueError if validation fails, which instructs the user to check.
    """
    errors = []
    
    # 1. Check for missing critical fields
    if not data.get("invoice_number"):
        errors.append("Missing 'invoice_number'.")
    if not data.get("invoice_date"):
        errors.append("Missing 'invoice_date'.")
    if data.get("total_amount") is None: # Allow 0.0 but not null
        errors.append("Missing 'total_amount'.")
    if not data.get("vendor_name"):
        errors.append("Missing 'vendor_name'.")
    if not data.get("customer_name"):
        errors.append("Missing 'customer_name'.")
        
    # 2. Financial Sanity Check
    try:
        total = float(data.get("total_amount", 0.0) or 0.0)
        subtotal = float(data.get("subtotal", 0.0) or 0.0)
        vat_sum = sum(float(item.get("tax_amount", 0.0) or 0.0) for item in data.get("vat_breakdown", []))
        
        if vat_sum == 0.0 and data.get("total_vat"):
            vat_sum = float(data.get("total_vat", 0.0) or 0.0)
            
        # Allow for a small rounding difference (e.g., 1 EUR/USD/etc.)
        if total != 0 and abs((subtotal + vat_sum) - total) > 1.0:
            errors.append(
                f"Financial Mismatch: Subtotal ({subtotal}) + VAT ({vat_sum}) "
                f"does not equal Total ({total})."
            )
    except Exception:
        errors.append("Could not perform financial sanity check due to invalid numbers.")
        
    # 3. Raise the error that instructs the user to check
    if errors:
        error_message = f"Manual review required for {filename}: {'. '.join(errors)}"
        logging.error(error_message)
        raise ValueError(error_message)

    logging.info(f"Successfully validated extraction for {filename}.")

def robust_invoice_processor(pdf_bytes: bytes, filename: str) -> dict:
    """
    Runs the complete 3-step extraction and validation pipeline.
    """
    # Step 1: Get Text (with OCR fallback)
    invoice_text = get_text_from_pdf(pdf_bytes, filename)
    
    # Step 2: Structure Data
    extracted_data = structure_text_with_llm(invoice_text, filename)
    
    # Step 3: Validate Data
    validate_extraction(extracted_data, filename)
    
    # Success! Return the clean, validated data
    return extracted_data

# ----------------------------------------------------------------------------
# Helpers: Kept your originals
# ----------------------------------------------------------------------------

def _normalize_company_name(name: str) -> str:
    if not name:
        return ""
    # Casefold (stronger than lower), strip punctuation & multiple spaces
    n = name.casefold()
    n = re.sub(r"[\s\-_/.,()]+", " ", n)
    return n.strip()


def _split_company_list(raw: str) -> List[str]:
    # Accept comma/newline/semicolon separated
    if not raw:
        return []
    parts = re.split(r"[,\n;]", raw)
    cleaned = [p.strip() for p in parts if p and p.strip()]
    return cleaned

# ----------------------------------------------------------------------------
# Mapping & Classification (Modified to fit new pipeline)
# ----------------------------------------------------------------------------

def _map_llm_output_to_register_entry(llm_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Maps the rich, validated JSON from the LLM to your final register entry format.
    This REPLACES your old _map_transaction_to_register_entry
    """
    # Get the main description from the first line item, or join all
    description = ""
    if llm_data.get("line_items"):
        description = llm_data["line_items"][0].get("description", "")
    
    return {
        "Date": llm_data.get("invoice_date"),
        "Invoice Number": llm_data.get("invoice_number"),
        "Vendor Name": llm_data.get("vendor_name"),
        "Customer Name": llm_data.get("customer_name"),
        "Type": "Unclassified",  # This will be set by _classify_type
        "Nett Amount": llm_data.get("subtotal") or 0.0,
        "VAT Amount": llm_data.get("total_vat") or 0.0,
        "Gross Amount": llm_data.get("total_amount") or 0.0,
        "Currency": llm_data.get("currency") or "EUR",
        "Description": description,
        # Optional: keep the full data for debugging
        "Full_Extraction_Data": llm_data 
    }


def _classify_type(register_entry: Dict[str, Any], our_companies_list: List[str]) -> str:
    """
    (Your original function - no changes needed)
    Decide Purchase vs Sales.
    """
    vendor_name_norm = _normalize_company_name(register_entry.get("Vendor Name") or "")
    customer_name_norm = _normalize_company_name(register_entry.get("Customer Name") or "")

    our_norms = [_normalize_company_name(x) for x in our_companies_list]

    for oc in our_norms:
        if oc and oc in customer_name_norm:
            return "Purchase"
        if oc and oc in vendor_name_norm:
            return "Sales"
    return register_entry.get("Type") or "Unclassified"


# ----------------------------------------------------------------------------
# FastAPI app (Your original code, re-wired)
# ----------------------------------------------------------------------------

app = FastAPI(
    title="Invoice Transaction Register Extractor",
    description=(
        "Upload invoice PDFs and extract structured transaction register data. "
        "Automatically classifies as Purchase or Sales."
    ),
    version="3.0.0 (Robust Pipeline)", # Updated version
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
        "message": "Robust Invoice Transaction Register Extractor API", # Updated message
        "docs": "/docs",
        "endpoints": {
            "upload": "POST /upload - Upload a single invoice PDF",
            "upload_multiple": "POST /upload-multiple - Upload multiple invoice PDFs",
        },
        "supported_formats": ["PDF"],
        "pipeline": ["PyPDF2", "AWS Textract (Fallback)", "LLM", "Validation"]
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
    try:
        # Keep your original validation
        if not (file.content_type or "").startswith("application/pdf"):
            return JSONResponse(status_code=400, content={
                "filename": file.filename, "status": "error",
                "error": f"Unsupported content-type: {file.content_type}. Only application/pdf is accepted."
            })

        our_companies_list = _split_company_list(our_companies)
        if not our_companies_list:
            return JSONResponse(status_code=400, content={
                "filename": file.filename, "status": "error",
                "error": "No company name(s) provided. Provide a single name or a comma/newline-separated list."
            })

        file_bytes = await file.read()
        
        # --- THIS IS THE MODIFIED PART ---
        logging.info(f"Processing {file.filename} with robust pipeline...")
        
        # 1. Call the main pipeline function
        llm_data = robust_invoice_processor(file_bytes, file.filename)
        
        # 2. Map to register format
        register_entry = _map_llm_output_to_register_entry(llm_data)
        
        # 3. Classify
        register_entry["Type"] = _classify_type(register_entry, our_companies_list)
        # --- END MODIFIED PART ---

        return {
            "filename": file.filename,
            "status": "success",
            "register_entry": register_entry,
        }
    except Exception as e:
        # This now catches errors from the robust pipeline,
        # including the "Manual review required..." message.
        logging.exception(f"Error processing {file.filename}")
        return JSONResponse(status_code=500, content={
            "filename": file.filename,
            "status": "error",
            "error": str(e), # Pass the user-friendly error message
            "register_entry": None,
        })


@app.post("/upload-multiple")
async def upload_multiple_and_extract(
    files: List[UploadFile] = File(...),
    our_companies: str = Form(
        ..., description=(
            "Company name(s): single or comma-/newline-separated"
        )
    ),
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

        # Logic from your process_multiple_invoices is now in the endpoint
        results = []
        
        for file in files:
            if not file.filename or not (file.content_type or "").startswith("application/pdf"):
                logging.warning(f"Skipping invalid file: {file.filename}")
                results.append({
                    "file_name": file.filename or "unknown",
                    "status": "error",
                    "error": "Invalid file or content type (not PDF).",
                    "register_entry": None,
                })
                continue

            logging.info(f"— Processing file: {file.filename}")
            try:
                file_bytes = await file.read()
                if not file_bytes:
                     raise ValueError("File is empty.")

                # --- THIS IS THE MODIFIED PART ---
                # 1. Call the main pipeline function
                llm_data = robust_invoice_processor(file_bytes, file.filename)
                
                # 2. Map to register format
                register_entry = _map_llm_output_to_register_entry(llm_data)
                
                # 3. Classify
                register_entry["Type"] = _classify_type(register_entry, our_companies_list)
                # --- END MODIFIED PART ---
                
                results.append({
                    "file_name": file.filename,
                    "status": "success",
                    "register_entry": register_entry,
                })
                
            except Exception as e:
                # This catches errors from the pipeline (e.g., "Manual review required...")
                logging.exception(f"Failed to process {file.filename}")
                results.append({
                    "file_name": file.filename,
                    "status": "error",
                    "error": str(e), # The user-friendly error
                    "register_entry": None,
                })

        # Your original summary logic is perfect
        total_files = len(files)
        successful_files = sum(1 for r in results if r.get("status") == "success")
        failed_files = sum(1 for r in results if r.get("status") == "error")

        total_nett = 0.0
        total_vat = 0.0
        total_gross = 0.0
        for r in results:
            if r.get("status") == "success" and r.get("register_entry"):
                e = r["register_entry"]
                # You may want to add currency conversion here later
                total_nett += float(e.get("Nett Amount", 0.0) or 0.0)
                total_vat += float(e.get("VAT Amount", 0.0) or 0.0)
                total_gross += float(e.get("Gross Amount", 0.0) or 0.0)

        return {
            "status": "success",
            "summary": {
                "total_files": total_files,
                "successful_files": successful_files,
                "failed_files": failed_files,
                "total_nett_amount": round(total_nett, 2),
                "total_vat_amount": round(total_vat, 2),
                "total_gross_amount": round(total_gross, 2),
                "note": "Totals are summed regardless of currency."
            },
            "results": results,
        }
    except Exception as e:
        logging.exception("Error processing multiple files")
        return JSONResponse(status_code=500, content={
            "status": "error",
            "error": str(e),
            "results": [],
        })


# Local dev entrypoint
if __name__ == "__main__":
    import uvicorn
    # logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s") # Moved to top
    logging.info("Starting uvicorn server at http://127.0.0.1:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000)
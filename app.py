from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from processor import extract_transactions_from_file
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Initialize FastAPI
app = FastAPI(
    title="Bank Statement Extractor",
    description="Upload bank statement PDFs or CSV files and get structured transaction data. Supports multiple bank formats.",
    version="2.0.0"
)

# CORS Setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Bank Statement Extractor API",
        "docs": "http://localhost:8000/docs",
        "endpoints": {
            "upload": "POST /upload - Upload bank statement PDF or CSV file and get structured transactions"
        },
        "supported_formats": ["PDF", "CSV"]
    }

@app.post("/upload")
async def upload_and_extract(file: UploadFile = File(...)):
    """
    Upload a bank statement file (PDF or CSV) and extract structured transaction data.
    Supports multiple bank statement formats automatically.
    Returns formatted transactions in a unified JSON format.
    """
    try:
        # Read file content
        file_content = await file.read()
        file_extension = file.filename.split('.')[-1].lower() if '.' in file.filename else ''
        
        # Extract transactions based on file type
        print(f"📄 Processing {file.filename} (type: {file_extension})...")
        transactions = extract_transactions_from_file(file_content, file_extension)
        
        if not transactions:
            return {
                "filename": file.filename,
                "file_type": file_extension.upper(),
                "status": "warning",
                "message": "No transactions found in the bank statement",
                "transactions": []
            }
        
        print(f"✅ Extracted {len(transactions)} transactions from {file.filename}")
        
        # Calculate summary
        total_paid_in = sum(t.get("paid_in", 0) or 0 for t in transactions)
        total_paid_out = sum(t.get("paid_out", 0) or 0 for t in transactions)
        
        return {
            "filename": file.filename,
            "file_type": file_extension.upper(),
            "status": "success",
            "total_transactions": len(transactions),
            "summary": {
                "total_paid_in": round(total_paid_in, 2),
                "total_paid_out": round(total_paid_out, 2),
                "net_amount": round(total_paid_in - total_paid_out, 2)
            },
            "transactions": transactions
        }
    
    except Exception as e:
        import traceback
        print(f"❌ Error processing {file.filename}: {str(e)}")
        print(traceback.format_exc())
        return {
            "filename": file.filename,
            "status": "error",
            "error": str(e),
            "transactions": []
        }

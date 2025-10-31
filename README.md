# VAT AI Backend

A FastAPI backend application for VAT analysis and invoice processing.

## Prerequisites

- Python 3.8 or higher
- AWS Account with S3 access (for storing PDFs and user data)
- OpenAI API key (for LLM-based invoice extraction)

## Setup Instructions

### 1. Install Python Dependencies

Create a virtual environment (recommended):

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS/Linux
python3 -m venv venv
source venv/bin/activate
```

Install required packages:

```bash
pip install -r requirements.txt
```

### 2. Configure AWS Credentials

The application uses AWS S3 for storage. Configure your AWS credentials using one of these methods:

**Option A: AWS CLI (Recommended)**
```bash
aws configure
```

**Option B: Environment Variables**
```bash
# Windows PowerShell
$env:AWS_ACCESS_KEY_ID="your-access-key"
$env:AWS_SECRET_ACCESS_KEY="your-secret-key"
$env:AWS_DEFAULT_REGION="your-region"

# Windows CMD
set AWS_ACCESS_KEY_ID=your-access-key
set AWS_SECRET_ACCESS_KEY=your-secret-key
set AWS_DEFAULT_REGION=your-region

# macOS/Linux
export AWS_ACCESS_KEY_ID="your-access-key"
export AWS_SECRET_ACCESS_KEY="your-secret-key"
export AWS_DEFAULT_REGION="your-region"
```

**Option C: Credentials File**
Create `~/.aws/credentials`:
```ini
[default]
aws_access_key_id = your-access-key
aws_secret_access_key = your-secret-key
region = your-region
```

### 3. Set Up S3 Bucket

Ensure you have an S3 bucket named `vatanalysis` (or update the bucket name in `app.py` line 29).

The application also uses a bucket named `vat-analysis` for user data (see `s3_utils.py` line 6). Make sure both buckets exist or update the bucket names in the code.

### 4. Configure Environment Variables

Create a `.env` file in the project root (copy from `.env.example`):

```bash
# Copy the example file
copy .env.example .env    # Windows
# or
cp .env.example .env      # macOS/Linux
```

Then edit `.env` and add your actual values:

```env
JWT_SECRET_KEY=your-super-secret-jwt-key-here-change-in-production
OPENAI_API_KEY=your-openai-api-key-here
```

**Important:** 
- The `.env` file is automatically loaded by the application
- Never commit your `.env` file to version control (it's in `.gitignore`)
- Generate a strong JWT secret key for production: `python -c "import secrets; print(secrets.token_urlsafe(32))"`
- Get your OpenAI API key from: https://platform.openai.com/api-keys
- The application uses GPT-4o model for invoice processing

### 5. Run the Application

Start the FastAPI server using Uvicorn:

```bash
# Development server (with auto-reload)
uvicorn app:app --reload --host 0.0.0.0 --port 8000

# Production server
uvicorn app:app --host 0.0.0.0 --port 8000
```

The API will be available at:
- **Local:** http://localhost:8000
- **API Docs:** http://localhost:8000/docs (Swagger UI)
- **Alternative Docs:** http://localhost:8000/redoc (ReDoc)

## API Endpoints

- `POST /signup` - User registration
- `POST /login` - User authentication
- `POST /upload` - Upload PDF invoices (requires Bearer token)
- `POST /trigger` - Trigger VAT analysis (requires Bearer token)
- `GET /vat-summary` - Get VAT summary by year (requires Bearer token)
- `GET /transactions` - Get transaction details (requires Bearer token)
- `POST /logout` - User logout (requires Bearer token)

## Usage Example

1. **Sign up a new user:**
```bash
curl -X POST http://localhost:8000/signup \
  -H "Content-Type: application/json" \
  -d '{"username": "testuser", "password": "testpass123"}'
```

2. **Login:**
```bash
curl -X POST http://localhost:8000/login \
  -H "Content-Type: application/json" \
  -d '{"username": "testuser", "password": "testpass123"}'
```

3. **Upload PDFs (use the token from login):**
```bash
curl -X POST http://localhost:8000/upload \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -F "files=@invoice1.pdf" \
  -F "files=@invoice2.pdf"
```

4. **Trigger VAT Analysis:**
```bash
curl -X POST http://localhost:8000/trigger \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

5. **Get VAT Summary:**
```bash
curl -X GET "http://localhost:8000/vat-summary?year=2024" \
  -H "Authorization: Bearer YOUR_TOKEN_HERE"
```

## Troubleshooting

### AWS Credentials Issues
- Ensure AWS credentials are properly configured
- Verify S3 bucket names match in `app.py` and `s3_utils.py`
- Check bucket permissions allow read/write access

### Port Already in Use
If port 8000 is already in use, specify a different port:
```bash
uvicorn app:app --reload --port 8001
```

### Missing Dependencies
If you encounter import errors, ensure all packages are installed:
```bash
pip install -r requirements.txt
```

## Project Structure

```
backend_functionality-master/
├── app.py              # Main FastAPI application and routes
├── auth_utils.py       # Authentication utilities (JWT, password hashing)
├── s3_utils.py         # S3 operations for user management
├── processor.py        # PDF processing and VAT analysis logic
├── requirements.txt    # Python dependencies
└── README.md          # This file
```

## Notes

- The application supports up to 20 PDFs per user
- JWT tokens expire after 1 hour (configurable in `auth_utils.py`)
- CORS is currently set to allow all origins (`allow_origins=["*"]`) - restrict this for production


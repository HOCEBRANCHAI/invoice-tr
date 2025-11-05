# Setup Guide for Invoice Transaction Register Extractor

This guide will help you configure your application with the required API keys.

## Step 1: Install All Required Libraries

Make sure you're in your virtual environment (venv), then run:

```bash
pip install -r requirements.txt
```

Or install individually:

```bash
pip install fastapi uvicorn python-multipart "openai>=1.0" "boto3>=1.20" "pypdf2>=3.0" pdfplumber python-dotenv pandas openpyxl
```

## Step 2: Create Your .env Configuration File

1. Navigate to the project folder: `C:\Users\rohin\Downloads\VAT ai\backend_functionality-master\`
2. Create a new file named exactly `.env` (period, then 'env' - no extension)
3. **Important:** Make sure the file is named `.env` not `.env.txt` or `env.txt`

## Step 3: Add Your API Keys to the .env File

Copy the following template into your `.env` file and replace the placeholder values with your actual API keys:

```env
# ==============================================================================
# 1. OpenAI Configuration (REQUIRED for PDF invoice processing)
# =============================================================================
# Get your API key from: https://platform.openai.com/api-keys
OPENAI_API_KEY="sk-your-openai-api-key-here"

# ==============================================================================
# 2. AWS Textract (OCR) Configuration (OPTIONAL - for enhanced PDF extraction)
# =============================================================================
# Get these from the IAM service in your AWS account
# Important: The AWS user must have permission to use Textract.
# The simplest policy to attach to your user is: AmazonTextractFullAccess

AWS_ACCESS_KEY_ID="AKIA-your-aws-access-key-id-here"
AWS_SECRET_ACCESS_KEY="your-aws-secret-access-key-here"
AWS_DEFAULT_REGION="us-east-1"
```

### Where to Get Your API Keys:

#### OpenAI API Key (REQUIRED):
1. Go to: https://platform.openai.com/api-keys
2. Sign in or create an account
3. Click "Create new secret key"
4. Copy the key (it starts with `sk-`)
5. Paste it in your `.env` file after `OPENAI_API_KEY="`

#### AWS Keys (OPTIONAL):
1. Go to AWS Console → IAM → Users
2. Create a new user or select an existing one
3. Go to "Security credentials" tab
4. Create access key
5. Copy the Access Key ID and Secret Access Key
6. **Important:** Attach the `AmazonTextractFullAccess` policy to this user
7. Paste the keys in your `.env` file

**Note:** AWS keys are optional. If you don't provide them, the app will use pdfplumber for PDF extraction (which works fine for most invoices).

## Step 4: Verify Your .env File

Your `.env` file should look something like this (with real keys):

```env
OPENAI_API_KEY="sk-proj-abc123..."
AWS_ACCESS_KEY_ID="AKIAIOSFODNN7EXAMPLE"
AWS_SECRET_ACCESS_KEY="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
AWS_DEFAULT_REGION="us-east-1"
```

## Step 5: Run the Application

Start your server:

```bash
uvicorn app:app --reload
```

Or if you're running from the app.py file directly:

```bash
python app:app
```

The server should start on `http://127.0.0.1:8000`

## Troubleshooting

### Error: "OPENAI_API_KEY not found"
- Make sure your `.env` file is in the same folder as `app.py`
- Check that the file is named exactly `.env` (not `.env.txt`)
- Verify the key is inside double quotes: `OPENAI_API_KEY="sk-..."`

### Error: "AWS Textract not available"
- This is OK if you don't need AWS Textract
- The app will use pdfplumber instead
- If you want to use AWS Textract, check your AWS credentials and permissions

### Error: "Module not found"
- Make sure you installed all packages: `pip install -r requirements.txt`
- Make sure you're in your virtual environment (venv)

## Security Note

⚠️ **IMPORTANT:** Never commit your `.env` file to version control (Git). It should be in your `.gitignore` file.


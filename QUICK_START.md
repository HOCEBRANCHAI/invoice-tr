# 🚀 Quick Start Guide

## Step-by-Step: Running the VAT AI Backend

### ✅ Prerequisites Check

You should have:
- ✅ Python 3.8+ (You have Python 3.12.9)
- ✅ Virtual environment created
- ✅ Dependencies installed
- ✅ `.env` file configured

---

## Step 1: Navigate to Project Directory

```powershell
cd "C:\Users\rohin\Downloads\VAT ai\backend_functionality-master"
```

---

## Step 2: Activate Virtual Environment

```powershell
# If not already activated
venv\Scripts\activate
```

You should see `(venv)` in your prompt.

---

## Step 3: Verify Dependencies Are Installed

```powershell
pip list | Select-String "fastapi|uvicorn|openai"
```

Should show: `fastapi`, `uvicorn`, `openai`

If not installed:
```powershell
pip install -r requirements.txt
```

---

## Step 4: Check Your .env File

Make sure your `.env` file exists and has:

```env
JWT_SECRET_KEY=your-jwt-secret-key-here
OPENAI_API_KEY=sk-your-openai-api-key-here
```

**If you don't have a .env file:**

```powershell
# Copy from example
copy .env.example .env

# Generate JWT secret key
python -c "import secrets; print(secrets.token_urlsafe(32))"

# Edit .env file and add your keys
notepad .env
```

---

## Step 5: Configure AWS Credentials (Required for S3)

The app uses AWS S3. Choose one method:

**Option A: AWS CLI (Easiest)**
```powershell
aws configure
```

**Option B: Environment Variables**
```powershell
$env:AWS_ACCESS_KEY_ID="your-access-key"
$env:AWS_SECRET_ACCESS_KEY="your-secret-key"
$env:AWS_DEFAULT_REGION="us-east-1"
```

---

## Step 6: Run the Server

```powershell
# Development mode (with auto-reload)
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

You should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
INFO:     Started reloader process
INFO:     Started server process
INFO:     Waiting for application startup.
INFO:     Application startup complete.
```

---

## Step 7: Access the API

### 🌐 API Endpoints:

- **API Base URL:** http://localhost:8000
- **Interactive Docs (Swagger):** http://localhost:8000/docs
- **Alternative Docs (ReDoc):** http://localhost:8000/redoc

### 📋 Available Endpoints:

- `POST /signup` - Create new user account
- `POST /login` - Login and get JWT token
- `POST /upload` - Upload PDF invoices (requires Bearer token)
- `POST /trigger` - Process VAT analysis (requires Bearer token)
- `GET /vat-summary` - Get VAT summary (requires Bearer token)
- `GET /transactions` - Get transactions (requires Bearer token)
- `POST /logout` - Logout (requires Bearer token)

---

## 🔥 Quick Test

### 1. Sign up a new user:
```powershell
curl -X POST http://localhost:8000/signup `
  -H "Content-Type: application/json" `
  -d '{\"username\": \"testuser\", \"password\": \"testpass123\"}'
```

### 2. Login:
```powershell
curl -X POST http://localhost:8000/login `
  -H "Content-Type: application/json" `
  -d '{\"username\": \"testuser\", \"password\": \"testpass123\"}'
```

Save the `token` from the response.

### 3. Upload a PDF:
```powershell
curl -X POST http://localhost:8000/upload `
  -H "Authorization: Bearer YOUR_TOKEN_HERE" `
  -F "files=@invoice.pdf"
```

---

## ⚠️ Troubleshooting

### Problem: "ModuleNotFoundError"
**Solution:** Make sure virtual environment is activated and dependencies are installed:
```powershell
venv\Scripts\activate
pip install -r requirements.txt
```

### Problem: "OPENAI_API_KEY environment variable is required"
**Solution:** Check your `.env` file exists and has `OPENAI_API_KEY=sk-...`

### Problem: "Port 8000 already in use"
**Solution:** Use a different port:
```powershell
uvicorn app:app --reload --port 8001
```

### Problem: AWS S3 errors
**Solution:** Configure AWS credentials using `aws configure` or environment variables

### Problem: "Invalid token" errors
**Solution:** Make sure you're using the token from `/login` response in the `Authorization: Bearer TOKEN` header

---

## 📝 Using Without Authentication

If you want to skip JWT authentication (for development):

```powershell
# Backup original
Rename-Item app.py app_with_auth.py

# Use no-auth version
Rename-Item app_no_auth.py app.py

# Run as usual
uvicorn app:app --reload
```

---

## 🎯 Next Steps

1. ✅ Server running on http://localhost:8000
2. ✅ Visit http://localhost:8000/docs for interactive API testing
3. ✅ Upload PDF invoices via `/upload` endpoint
4. ✅ Process them via `/trigger` endpoint
5. ✅ View results via `/vat-summary` endpoint

---

## 💡 Tips

- **Keep the terminal open** - The server runs in the foreground
- **Use `--reload`** - Automatically restarts when you change code
- **Check logs** - All errors and info will appear in the terminal
- **Use Swagger UI** - http://localhost:8000/docs is great for testing


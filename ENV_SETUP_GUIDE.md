# .env File Setup Guide

## What is a .env file?

A `.env` file stores sensitive configuration values (like API keys and secrets) that your application needs to run. This file should **NEVER** be committed to version control.

## Required .env File Format

Create a file named `.env` in the `backend_functionality-master` directory with the following content:

```env
JWT_SECRET_KEY=your-jwt-secret-key-here
OPENAI_API_KEY=your-openai-api-key-here
```

## How to Get Each Value

### 1. JWT_SECRET_KEY

**What it is:** A secret key used to sign and verify JWT authentication tokens.

**How to generate it:**

**Option A: Using Python (Recommended)**
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

This will output a secure random key like: `X4dRWMLViihYIKkz7wh8sYtNIqLUmm_lvdT-E5U-3cM`

**Option B: Use a default (Development only)**
For development/testing, you can use: `my_super_secret_dev_key`
⚠️ **Warning:** Never use the default key in production!

**Example:**
```env
JWT_SECRET_KEY=X4dRWMLViihYIKkz7wh8sYtNIqLUmm_lvdT-E5U-3cM
```

---

### 2. OPENAI_API_KEY

**What it is:** Your OpenAI API key for processing PDF invoices using GPT-4o.

**How to get it:**

1. **Visit OpenAI Platform:**
   - Go to: https://platform.openai.com/api-keys
   - Sign in with your OpenAI account (create one if needed)

2. **Create a new API key:**
   - Click "Create new secret key"
   - Give it a name (e.g., "VAT AI Backend")
   - Copy the generated API key immediately (it starts with `sk-...`)
   - ⚠️ **Important:** You can only see the key once! Save it securely.

3. **Add it to your .env file:**
   ```env
   OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ```

⚠️ **Important:** 
- Keep your API key secret! Don't share it publicly
- The application uses GPT-4o model which requires an OpenAI account with API access
- Make sure you have sufficient credits/billing set up in your OpenAI account

---

## Step-by-Step: Creating Your .env File

### Method 1: Copy from Template (Easiest)

```powershell
# Navigate to the project directory
cd "C:\Users\rohin\Downloads\VAT ai\backend_functionality-master"

# Copy the example file
copy .env.example .env

# Then edit .env with your actual values (use Notepad, VS Code, or any text editor)
notepad .env
```

### Method 2: Create Manually

1. **Create the file:**
   ```powershell
   cd "C:\Users\rohin\Downloads\VAT ai\backend_functionality-master"
   New-Item -Path .env -ItemType File
   ```

2. **Open it in a text editor:**
   ```powershell
   notepad .env
   ```

3. **Add your values:**
   ```env
   JWT_SECRET_KEY=your-generated-jwt-key-here
   OPENAI_API_KEY=your-openai-api-key-here
   ```

4. **Save and close**

---

## Complete .env File Example

Here's what a complete `.env` file should look like:

```env
# JWT Secret Key for token generation
# Generated using: python -c "import secrets; print(secrets.token_urlsafe(32))"
JWT_SECRET_KEY=X4dRWMLViihYIKkz7wh8sYtNIqLUmm_lvdT-E5U-3cM

# OpenAI API Key
# Get from: https://platform.openai.com/api-keys
OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

**Note:** Replace the example values above with your actual keys!

---

## Optional: AWS Credentials

If you're using AWS S3 (which this project does), you can also add AWS credentials to your `.env` file:

```env
AWS_ACCESS_KEY_ID=your-aws-access-key-id
AWS_SECRET_ACCESS_KEY=your-aws-secret-access-key
AWS_DEFAULT_REGION=us-east-1
```

**How to get AWS credentials:**
1. Log in to AWS Console: https://console.aws.amazon.com
2. Go to IAM → Users → Your User → Security Credentials
3. Create Access Key → Download credentials
4. Or use AWS CLI: `aws configure`

**Alternative:** You can also configure AWS using `aws configure` command instead of .env file.

---

## Verify Your .env File

After creating your `.env` file, verify it's in the correct location:

```powershell
# Check if file exists
Test-Path .env

# View contents (be careful - don't share publicly!)
Get-Content .env
```

---

## Important Security Notes

✅ **DO:**
- Keep your `.env` file private
- Use strong, random keys for production
- Add `.env` to `.gitignore` (already done)
- Use different keys for development and production

❌ **DON'T:**
- Commit `.env` to version control
- Share your API keys publicly
- Use weak/default keys in production
- Hardcode secrets in your code

---

## Troubleshooting

**Problem:** Application can't find environment variables
- **Solution:** Make sure `.env` is in the same directory as `app.py`

**Problem:** "Invalid API key" error
- **Solution:** Double-check your `OPENAI_API_KEY` - make sure there are no extra spaces or quotes. Verify it starts with `sk-`

**Problem:** "Invalid token" error for authentication
- **Solution:** Verify your `JWT_SECRET_KEY` is set correctly and matches between sessions

---

## Quick Setup Commands

```powershell
# 1. Generate JWT secret key
python -c "import secrets; print(secrets.token_urlsafe(32))"

# 2. Copy template to create .env
copy .env.example .env

# 3. Open .env in editor
notepad .env

# 4. Verify it exists
Test-Path .env
```


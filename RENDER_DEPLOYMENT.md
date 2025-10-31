# Render Deployment Guide

## Prerequisites

1. **GitHub Account** - Your code should be in a GitHub repository
2. **Render Account** - Sign up at https://render.com
3. **OpenAI API Key** - Required for PDF processing

## Step 1: Push Code to GitHub

```powershell
# Initialize git (if not already done)
git init

# Add all files
git add .

# Commit
git commit -m "Initial commit: Bank Statement Extractor API"

# Add your GitHub repository as remote (replace with your repo URL)
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git

# Push to GitHub
git push -u origin main
```

## Step 2: Deploy to Render

### Option A: Using Render Dashboard (Recommended)

1. **Go to Render Dashboard:**
   - Visit: https://dashboard.render.com
   - Click "New +" → "Web Service"

2. **Connect Your Repository:**
   - Connect your GitHub account
   - Select your repository
   - Render will auto-detect it's a Python app

3. **Configure the Service:**
   - **Name:** `bank-statement-extractor` (or your preferred name)
   - **Region:** Choose closest to your users
   - **Branch:** `main` (or your default branch)
   - **Root Directory:** Leave empty (or `backend_functionality-master` if you have nested structure)
   - **Environment:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`

4. **Environment Variables:**
   Add these in Render's Environment Variables section:
   ```
   OPENAI_API_KEY=sk-your-actual-api-key-here
   ```
   
   Optional (if using AWS Textract):
   ```
   AWS_ACCESS_KEY_ID=your-aws-key
   AWS_SECRET_ACCESS_KEY=your-aws-secret
   AWS_DEFAULT_REGION=us-east-1
   ```

5. **Click "Create Web Service"**

6. **Wait for Deployment:**
   - Render will build and deploy your app
   - First deployment takes 5-10 minutes
   - You'll get a URL like: `https://your-app-name.onrender.com`

### Option B: Using Render Blueprint (render.yaml)

If you want to use Infrastructure as Code, create a `render.yaml` file:

```yaml
services:
  - type: web
    name: bank-statement-extractor
    env: python
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn app:app --host 0.0.0.0 --port $PORT
    envVars:
      - key: OPENAI_API_KEY
        sync: false  # You'll need to set this manually in Render dashboard
```

## Step 3: Configure Environment Variables in Render

1. Go to your service in Render dashboard
2. Click on "Environment" tab
3. Add environment variables:
   - `OPENAI_API_KEY` = your actual OpenAI API key
   - (Optional) AWS credentials if using Textract

## Step 4: Test Your Deployment

Once deployed, test your API:

```bash
# Check health endpoint
curl https://your-app-name.onrender.com/

# Test upload (replace with your actual URL)
curl -X POST https://your-app-name.onrender.com/upload \
  -F "file=@your-statement.pdf"
```

## Important Notes

### Production Considerations:

1. **CORS Configuration:**
   - Currently allows all origins (`*`)
   - For production, update `app.py` to specify your frontend domain:
   ```python
   allow_origins=["https://your-frontend-domain.com"]
   ```

2. **File Size Limits:**
   - Render has default limits
   - For large files, consider adding size validation in `app.py`

3. **Timeout Settings:**
   - Render free tier has 30-second timeout
   - Large PDFs might timeout - consider upgrading plan or optimizing processing

4. **API Rate Limits:**
   - OpenAI has rate limits
   - Consider adding rate limiting middleware

5. **Monitoring:**
   - Use Render's built-in logs
   - Set up error tracking (e.g., Sentry)

6. **AWS Textract:**
   - Only works if AWS credentials are configured
   - Will fall back to pdfplumber if not available
   - Make sure to set AWS credentials in Render if needed

## Troubleshooting

### Common Issues:

1. **Build Fails:**
   - Check Python version matches `runtime.txt`
   - Verify all dependencies in `requirements.txt`

2. **App Crashes:**
   - Check logs in Render dashboard
   - Verify environment variables are set correctly

3. **Timeout Errors:**
   - Upgrade to paid plan for longer timeouts
   - Optimize PDF processing

4. **OpenAI API Errors:**
   - Verify API key is correct
   - Check OpenAI account has credits

## Render Pricing

- **Free Tier:** 
  - 750 hours/month
  - Sleeps after 15 mins inactivity
  - 30-second request timeout
  
- **Starter Plan ($7/month):**
  - Always-on
  - 90-second timeout
  - Better for production

## Support

- Render Docs: https://render.com/docs
- Render Community: https://community.render.com


# Guide: Removing JWT Authentication

## What is JWT Used For?

**JWT (JSON Web Tokens)** is used for:

1. **User Authentication** - Users login/signup and receive a token
2. **Authorization** - Protected endpoints require a valid token
3. **User Identification** - Token contains username to:
   - Store PDFs in user-specific folders (`./data/<username>/`)
   - Retrieve user-specific VAT summaries
   - Track which user uploaded which files
   - Enforce per-user limits (20 PDFs per user)

## ⚠️ Important: What Happens If You Remove JWT?

**Without JWT:**
- ❌ **No user isolation** - All users share the same data
- ❌ **No security** - Anyone can access/modify any data
- ❌ **No authentication** - No way to know who is making requests
- ❌ **No multi-user support** - Everyone uses the same account

**This is ONLY safe for:**
- ✅ Single-user applications
- ✅ Development/testing environments
- ✅ Internal tools with network-level security

**NOT safe for:**
- ❌ Production applications
- ❌ Public APIs
- ❌ Multi-user scenarios
- ❌ Any application exposed to the internet

## How to Remove JWT (Option 1: Use No-Auth Version)

I've created `app_no_auth.py` which removes all JWT authentication.

**To use it:**

1. **Rename files:**
   ```powershell
   # Backup original
   Rename-Item app.py app_with_auth.py
   
   # Use no-auth version
   Rename-Item app_no_auth.py app.py
   ```

2. **Run the application:**
   ```powershell
   uvicorn app:app --reload
   ```

3. **API Changes:**
   - ✅ No `/signup` or `/login` endpoints
   - ✅ All endpoints work without `Authorization` header
   - ✅ Uses `DEFAULT_USERNAME = "default_user"` for all operations
   - ✅ Change `DEFAULT_USERNAME` in `app_no_auth.py` if needed

## How to Remove JWT (Option 2: Modify Existing Code)

If you want to modify `app.py` directly:

### Step 1: Remove JWT Dependencies

You can remove these from `requirements.txt`:
- `pyjwt` (JWT library)
- `passlib[bcrypt]` (password hashing)

But keep them if you might add auth back later.

### Step 2: Modify Each Protected Endpoint

**Before (with JWT):**
```python
@app.post("/upload")
async def upload_pdf(authorization: str = Header(...), files: List[UploadFile] = File(...)):
    token = authorization.split(" ")[1]
    username = validate_jwt(token)
    # ... rest of code
```

**After (without JWT):**
```python
@app.post("/upload")
async def upload_pdf(files: List[UploadFile] = File(...)):
    username = "default_user"  # or get from query param, etc.
    # ... rest of code
```

### Step 3: Remove Auth Routes

Remove or comment out:
- `/signup` endpoint
- `/login` endpoint

### Step 4: Update All Protected Endpoints

Find all endpoints with `authorization: str = Header(...)` and:
1. Remove the `authorization` parameter
2. Replace `username = validate_jwt(token)` with `username = "default_user"` or get from elsewhere

## Alternative: Keep JWT But Make It Optional

You could make JWT optional for development:

```python
@app.post("/upload")
async def upload_pdf(
    authorization: str = Header(None), 
    files: List[UploadFile] = File(...)
):
    if authorization:
        token = authorization.split(" ")[1]
        username = validate_jwt(token)
    else:
        username = "default_user"  # Development mode
    # ... rest of code
```

## Recommendation

**For Development/Testing:**
- Use `app_no_auth.py` (already created for you)

**For Production:**
- **Keep JWT** - It's essential for security and multi-user support
- If you truly don't need user isolation, consider:
  - Using API keys instead
  - Network-level security (VPN, firewall)
  - IP whitelisting

## Questions?

- **Q: Can I remove JWT for a single-user app?**
  - A: Yes, but make sure it's truly single-user and not exposed publicly.

- **Q: Will removing JWT break anything?**
  - A: The code will work, but you lose all security and user isolation.

- **Q: Can I add it back later?**
  - A: Yes, keep `app_with_auth.py` as backup.


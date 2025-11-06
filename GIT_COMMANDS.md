# Git Commands for Deployment

## Push Code to GitHub

### Basic Push (if already set up)
```bash
git add .
git commit -m "Your commit message"
git push origin main
```

### Complete Push (first time or new branch)
```bash
# Check status
git status

# Add all changes
git add .

# Commit changes
git commit -m "Your descriptive commit message"

# Push to remote
git push origin main
```

### Force Push (use with caution - only if needed)
```bash
git push -f origin main
```

## Clear Git Cache

### Clear Git Cache (remove files from tracking but keep locally)
```bash
# Remove all files from git cache
git rm -r --cached .

# Re-add files (respects .gitignore)
git add .

# Commit the cache removal
git commit -m "Clear git cache"
```

### Clear Specific File/Folder from Cache
```bash
# Remove specific file from cache
git rm --cached filename.txt

# Remove specific folder from cache
git rm -r --cached folder_name/

# Then commit
git commit -m "Remove cached files"
```

### Clear Build Cache (Python)
```bash
# Remove Python cache files
find . -type d -name __pycache__ -exec rm -r {} +
find . -type f -name "*.pyc" -delete

# Or on Windows PowerShell
Get-ChildItem -Path . -Recurse -Filter __pycache__ | Remove-Item -Recurse -Force
Get-ChildItem -Path . -Recurse -Filter *.pyc | Remove-Item -Force
```

## Complete Workflow (Push + Clear Cache)

### Option 1: Clear cache first, then push
```bash
# 1. Clear Python cache
Get-ChildItem -Path . -Recurse -Filter __pycache__ | Remove-Item -Recurse -Force
Get-ChildItem -Path . -Recurse -Filter *.pyc | Remove-Item -Force

# 2. Clear git cache (if needed)
git rm -r --cached .
git add .

# 3. Commit and push
git commit -m "Clear cache and update code"
git push origin main
```

### Option 2: Just push (cache already ignored)
```bash
# If __pycache__ is in .gitignore, just push
git add .
git commit -m "Update code"
git push origin main
```

## Check What Will Be Pushed

```bash
# See what files are staged
git status

# See what will be committed
git diff --cached

# See all changes
git diff
```

## Common Issues & Solutions

### Issue: "remote origin already exists"
```bash
# Check current remote
git remote -v

# Update remote URL
git remote set-url origin https://github.com/yourusername/your-repo.git

# Or remove and re-add
git remote remove origin
git remote add origin https://github.com/yourusername/your-repo.git
```

### Issue: "LF will be replaced by CRLF"
This is normal on Windows. To fix:
```bash
# Configure git to handle line endings
git config core.autocrlf true
```

### Issue: Need to update .gitignore
```bash
# After updating .gitignore, clear cache
git rm -r --cached .
git add .
git commit -m "Update .gitignore"
```

## Quick Push Commands

### Quick push (all changes)
```bash
git add . && git commit -m "Update" && git push origin main
```

### Quick push with status check
```bash
git status && git add . && git commit -m "Update" && git push origin main
```


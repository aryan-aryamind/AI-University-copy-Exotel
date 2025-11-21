# Exotel Inbound Setup - Complete Guide

## Current Status
✅ Flask server running on port 8008  
✅ Exotel calling `/voice` successfully  
❌ RAG API timing out (needs to be running)

## Quick Fix - Two Options

### Option 1: Use Local RAG API (Recommended)

**Step 1: Start RAG API Server**
Open a NEW terminal window and run:
```powershell
cd D:\AI_University - Copy\RAG_API
..\venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 6002 --reload
```

Or double-click: `start_rag_api.bat`

**Step 2: Expose RAG API via ngrok**
Open ANOTHER terminal and run:
```powershell
ngrok http 6002
```

Copy the HTTPS URL (e.g., `https://abc123.ngrok-free.app`)

**Step 3: Update server.py**
Change these 3 lines in `server.py`:
- Line 171: `API = "https://YOUR-NGROK-URL.ngrok-free.app/ask"`
- Line 269: `api_url = "https://YOUR-NGROK-URL.ngrok-free.app/ask"`
- Line 512: `API = "https://YOUR-NGROK-URL.ngrok-free.app/ask"`

**Step 4: Restart Flask server**
The Flask server will auto-reload when you save `server.py`

---

### Option 2: Use Hosted RAG API (If Available)

If you have a hosted RAG API, update `server.py` to use it:

Change all 3 instances of:
```python
API = "https://residential-pirates-spectacular-decreased.trycloudflare.com/ask"
```

To:
```python
API = "https://edu.shwetatech.com/rag/ask"  # or your hosted URL
```

---

## What You Need Running Simultaneously

| Service | Port | Tunnel | Status |
|---------|------|--------|--------|
| Flask Server | 8008 | ngrok/cloudflared | ✅ Running |
| RAG API | 6002 | ngrok (if local) | ❌ Need to start |

## Testing

1. **Test RAG API directly:**
```powershell
curl -X POST http://localhost:6002/ask -H "Content-Type: application/json" -d "{\"question\":\"test\",\"user\":\"default_user\",\"pdf\":\"default.pdf\",\"session_id\":\"test\"}"
```

2. **Test via tunnel:**
```powershell
curl -X POST https://YOUR-NGROK-URL.ngrok-free.app/ask -H "Content-Type: application/json" -d "{\"question\":\"test\",\"user\":\"default_user\",\"pdf\":\"default.pdf\",\"session_id\":\"test\"}"
```

3. **Make a test call** to your Exotel number

## Troubleshooting

**If RAG API times out:**
- ✅ Check RAG API is running: `http://localhost:6002/health`
- ✅ Check ngrok tunnel is active for port 6002
- ✅ Verify URL in `server.py` matches ngrok URL
- ✅ Check `uploads/default_user/default.pdf` exists

**If call still shows test message:**
- ✅ Verify Exotel flow is assigned to ExoPhone
- ✅ Check Exotel flow Primary URL points to Flask server
- ✅ Ensure both "When caller entered digits" and "When no input" paths are configured


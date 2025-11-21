# Inbound Call Setup Guide

## How Inbound Calls Work

When someone calls your **Twilio phone number**, Twilio will forward the call to your webhook URL, and your AI agent will answer using RAG.

## Step-by-Step Setup

### 1. Get Your Twilio Phone Number
- Your Twilio phone number is stored in the `TWILIO_NUMBER` environment variable
- This is the number that people will call
- Example: `+1234567890` (your actual Twilio number)

### 2. Expose Your Server to the Internet

Your server runs on `localhost:8008`, but Twilio needs to reach it from the internet. Use one of these:

**Option A: Using Cloudflare Tunnel (Recommended)**
```powershell
# Set alias (one time)
Set-Alias cloudflared C:\cloudflared\cloudflared.exe

# Start tunnel
cloudflared tunnel --url http://localhost:8008
```

**Option B: Using ngrok**
```bash
ngrok http 8008
```

**Option C: Using any other tunnel service**
- Any service that exposes `localhost:8008` to the internet

### 3. Get Your Public Webhook URL

After starting the tunnel, you'll get a public URL like:
- Cloudflare: `https://random-name.trycloudflare.com`
- ngrok: `https://random-name.ngrok.io`

**Important:** Copy this URL - you'll need it in the next step!

### 4. Configure Your Twilio Phone Number

1. Go to [Twilio Console](https://console.twilio.com/)
2. Navigate to: **Phone Numbers** → **Manage** → **Active Numbers**
3. Click on your Twilio phone number (the one in `TWILIO_NUMBER`)
4. Scroll to **Voice & Fax** section
5. In **A CALL COMES IN**, enter:
   ```
   https://your-tunnel-url.com/voice
   ```
   (Replace `your-tunnel-url.com` with your actual tunnel URL from step 3)
6. Set HTTP method to: **POST** (or **POST/GET**)
7. Click **Save**

### 5. Set Your WEBHOOK_URL Environment Variable

Make sure your `.env` file has:
```env
WEBHOOK_URL=https://your-tunnel-url.com
TWILIO_NUMBER=+1234567890  # Your Twilio phone number
TWILIO_SID=your_account_sid
TWILIO_AUTH=your_auth_token
```

### 6. Ensure Default PDF Exists

Make sure you have:
```
uploads/default_user/default.pdf
```

This PDF will be used for all inbound calls.

### 7. Start Your Server

```bash
python server.py
```

You should see:
```
Starting webhook server on http://localhost:8008
```

### 8. Test the Inbound Call

**Call your Twilio phone number from any phone!**

When you call:
1. Twilio receives the call
2. Twilio sends a webhook to `https://your-tunnel-url.com/voice`
3. Your server responds with a welcome message from RAG
4. You can ask questions and get answers from the RAG system

## Troubleshooting

### Call doesn't connect?
- Check that your tunnel is running and accessible
- Verify the webhook URL in Twilio matches your tunnel URL
- Check server logs for errors

### "Sorry, your document is missing"?
- Make sure `uploads/default_user/default.pdf` exists
- Check file permissions

### No answer from RAG?
- Check that RAG API is accessible: `https://edu.shwetatech.com/rag/ask`
- Check server logs for API errors

## Summary

**To receive inbound calls:**
1. Call your Twilio phone number (from `TWILIO_NUMBER`)
2. Twilio forwards to your webhook: `https://your-tunnel-url.com/voice`
3. Your AI agent answers using RAG from `default.pdf`
4. You can ask questions and get answers!

**The number to call = Your Twilio phone number (TWILIO_NUMBER)**


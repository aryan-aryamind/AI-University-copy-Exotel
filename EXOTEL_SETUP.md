# Exotel Inbound Call Setup Guide

## Overview

Based on your Exotel dashboard, you already have a **Custom App** created: **"abccompany51 Landing Flow"** (APP ID: 1121665). This guide will help you configure it to work with your AI voice agent.

## What You Already Have

✅ Custom App: "abccompany51 Landing Flow"  
✅ APP ID: 1121665  
✅ ExoPhones connected: Trial numbers are already assigned

## Step-by-Step Configuration

### 1. Expose Your Server to the Internet

Your server runs on `localhost:8008`. Expose it using:

**Using Cloudflare Tunnel:**
```powershell
Set-Alias cloudflared C:\cloudflared\cloudflared.exe
cloudflared tunnel --url http://localhost:8008
```

**Using ngrok:**
```bash
ngrok http 8008
```

**Copy the public URL** you get (e.g., `https://random-name.trycloudflare.com`)

### 2. Edit Your Existing Custom App

1. In Exotel dashboard, go to **App Bazaar** → **Installed Apps** tab
2. Find your app: **"abccompany51 Landing Flow"** (APP ID: 1121665)
3. Click the **Edit icon** (pencil icon) in the ACTION column
4. This will open the app configuration

### 3. Configure the Webhook URL

In the app editor, you need to set:

**Webhook/URL Field:**
```
https://your-tunnel-url.com/voice
```
(Replace `your-tunnel-url.com` with your actual tunnel URL from step 1)

**HTTP Method:**
- Select: **POST**

**Content Type:**
- Select: **application/x-www-form-urlencoded** or **application/json**

**Important Settings:**
- ✅ Enable **"Forward Call Data"** or **"Send Call Parameters"**
- ✅ Set **Response Format**: **TwiML** or **XML**
- ✅ Make sure the app is set to handle **inbound calls**

### 4. Save and Test

1. Click **Save** in the app editor
2. The app should now be configured to send webhooks to your server

### 5. Verify ExoPhone Connection

1. Go to **ExoPhones** section in Exotel dashboard
2. Check that your trial numbers are connected to **"abccompany51 Landing Flow"**
3. If not connected:
   - Click on the ExoPhone number
   - Under **"Inbound Call Flow"**, select **"abccompany51 Landing Flow"**
   - Save

### 6. Configure Environment Variables

Update your `.env` file:

```env
# Webhook URL (your public tunnel URL)
WEBHOOK_URL=https://your-tunnel-url.com

# Exotel App ID (optional - for reference)
EXOTEL_APP_ID=1121665

# Default PDF for RAG
# Make sure this exists: uploads/default_user/default.pdf
```

### 7. Ensure Default PDF Exists

Make sure you have:
```
uploads/default_user/default.pdf
```

This PDF will be used for all inbound calls via RAG.

### 8. Start Your Server

```bash
python server.py
```

You should see:
```
Starting webhook server on http://localhost:8008
```

### 9. Test the Inbound Call

**Call one of your Exotel trial numbers:**
- `07948518332` (TRIAL NUMBER)
- `09513886363` (Pin: 7043-1560-67)

When you call:
1. Exotel receives the call 
2. Exotel sends webhook to `https://your-tunnel-url.com/voice`
3. Your server responds with TwiML (welcome message from RAG)
4. You can ask questions and get answers from RAG

## How It Works

```
You call → Exotel Number → Exotel App (1121665) → Webhook to /voice → RAG answers
```

## Exotel Webhook Parameters

The code automatically handles Exotel's webhook format. Exotel typically sends:

| Parameter | Description | Example |
|-----------|-------------|---------|
| `CallUUID` or `CallId` | Unique call identifier | `abc123-def456` |
| `CallerNumber` or `From` | Caller's phone number | `+919876543210` |
| `CalledNumber` or `To` | Your Exotel number | `+911234567890` |
| `SpeechResult` | User's speech input | "What is the weather?" |

The code checks all these formats automatically.

## Testing Your Setup

### Test 1: Check Webhook is Accessible

```bash
curl -X POST https://your-tunnel-url.com/voice \
  -d "CallUUID=test123" \
  -d "CallerNumber=+919876543210" \
  -d "CalledNumber=+911234567890"
```

You should get TwiML XML response.

### Test 2: Check Server Logs

When a call comes in, check `webhook.log`:
```bash
tail -f webhook.log
```

You should see:
```
Inbound call - CallSid: abc123, From: +919876543210, To: +911234567890
```

### Test 3: Make a Test Call

1. Call your Exotel trial number
2. You should hear the welcome message from RAG
3. Ask a question
4. Get an answer from RAG

## Troubleshooting

### Call doesn't connect?
- ✅ Check that your tunnel is running
- ✅ Verify webhook URL in Exotel app matches your tunnel URL
- ✅ Check server logs: `webhook.log`
- ✅ Ensure app is assigned to ExoPhone

### "Sorry, your document is missing"?
- ✅ Make sure `uploads/default_user/default.pdf` exists
- ✅ Check file permissions

### No answer from RAG?
- ✅ Check RAG API: `https://edu.shwetatech.com/rag/ask`
- ✅ Check server logs for API errors
- ✅ Verify default.pdf is accessible

### Exotel not sending webhooks?
- ✅ Check Exotel dashboard → **CALLS** → **Inbox** (see call logs)
- ✅ Verify webhook URL is accessible (test with curl)
- ✅ Check app configuration (edit icon) - ensure URL is correct
- ✅ Check if Exotel requires authentication

### App not responding?
- ✅ Click **Edit** on your app (APP ID: 1121665)
- ✅ Verify webhook URL is correct
- ✅ Check HTTP method is POST
- ✅ Ensure app is saved

## Exotel Dashboard Features

- **CALLS → Inbox**: See all incoming calls
- **CALLS → Call Settings**: Configure call behavior
- **App Bazaar → Installed Apps**: Manage your apps
- **ExoPhones**: Manage your phone numbers

## Quick Reference

**Your Current Setup:**
- App Name: `abccompany51 Landing Flow`
- APP ID: `1121665`
- ExoPhones: Trial numbers connected
- Webhook URL: `https://your-tunnel-url.com/voice` (to be configured)

**Numbers to Call:**
- `07948518332` (TRIAL NUMBER)
- `09513886363` (Pin: 7043-1560-67)

## Summary

**To make it work:**
1. ✅ Start tunnel: `cloudflared tunnel --url http://localhost:8008`
2. ✅ Edit your app (APP ID: 1121665) - set webhook URL
3. ✅ Ensure `uploads/default_user/default.pdf` exists
4. ✅ Start server: `python server.py`
5. ✅ Call your Exotel trial number and test!

**The code already supports Exotel - just configure the webhook URL in your existing app!**

## Support

- Exotel Documentation: https://developer.exotel.com
- Exotel Support: support@exotel.com
- Check server logs: `webhook.log` for debugging
- Exotel Dashboard: https://my.exotel.com


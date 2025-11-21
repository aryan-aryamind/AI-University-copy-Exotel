# AI_University

```
(Do if working on local)
Set-Alias cloudflared C:\cloudflared\cloudflared.exe
cloudflared --version
cloudflared tunnel --url http://localhost:8000(change as per your need) 


5000 - call.py
8000 - server.py
In Twilio add the Call.py tunnel 5000


Open http://localhost:5000/call-control for Calling the number registered in Twilio

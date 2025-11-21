from flask import Flask, request, jsonify, send_from_directory, send_file, Response
from twilio.twiml.voice_response import VoiceResponse, Gather
from twilio.request_validator import RequestValidator
from twilio.rest import Client
from urllib.parse import quote
import os
import json
import re
import csv
import logging
import requests
from datetime import datetime
from dotenv import load_dotenv
import threading
from typing import Optional
from io import StringIO

# Import necessary modules
from google_stt import transcribe_with_language_detection
from model import summarize, is_bye, detect_language
from elevenlab import generate_speech
from google_tts import GoogleCloudTTS
from flask import render_template

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('webhook.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

tts_client = GoogleCloudTTS(cache_dir="static", enable_caching=True)

TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN")
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_SID")
TWILIO_AUTH_TOKEN_FULL = os.environ.get("TWILIO_AUTH")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_NUMBER")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")
VALIDATE_REQUESTS = os.environ.get("VALIDATE_REQUESTS", "false").lower() == "true"
UPLOADS_DIR = 'uploads'

# Thread-safe caches
answer_cache = {}
answer_cache_lock = threading.Lock()

call_status_cache = {}
call_status_cache_lock = threading.Lock()

call_session_cache = {}
call_session_cache_lock = threading.Lock()

# Initialize Twilio client
try:
    if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN_FULL:
        twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN_FULL)
        logger.info("Twilio client initialized successfully")
    else:
        twilio_client = None
        logger.warning("Twilio credentials not found. Call functionality will be disabled.")
except Exception as e:
    logger.warning(f"Could not initialize Twilio client: {e}")
    twilio_client = None

def safe_log(level, message):
    if level == 'info':
        logger.info(message)
    elif level == 'error':
        logger.error(message)
    elif level == 'warning':
        logger.warning(message)
    else:
        logger.debug(message)

def normalize_phone_number(num: str) -> str:
    if not isinstance(num, str):
        return ""
    num = num.strip().replace(" ", "").replace("-", "")
    if not num.startswith("+"):
        num = "+" + num
    return num

def find_user_folder_by_phone(phone_number: str) -> Optional[str]:
    phone_number = normalize_phone_number(phone_number)
    logger.info(f"Looking for user folder for phone number: {phone_number}")
    for user_folder in os.listdir(UPLOADS_DIR):
        user_path = os.path.join(UPLOADS_DIR, user_folder)
        if not os.path.isdir(user_path):
            continue
        for filename in os.listdir(user_path):
            if filename.endswith('.json') and filename != 'messages.json':
                json_path = os.path.join(user_path, filename)
                try:
                    with open(json_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    if isinstance(data, list):
                        for entry in data:
                            if isinstance(entry, dict):
                                for key in ["phonenumber", "phone_number", "phoneNumber"]:
                                    ph = entry.get(key)
                                    if ph:
                                        ph_norm = normalize_phone_number(ph)
                                        logger.debug(f"Checking phone {ph_norm} in {json_path}")
                                        if ph_norm == phone_number:
                                            logger.info(f"Found user folder '{user_folder}' for phone {phone_number}")
                                            return user_folder
                    elif isinstance(data, dict):
                        for v in data.values():
                            if isinstance(v, str):
                                v_norm = normalize_phone_number(v)
                                logger.debug(f"Checking phone {v_norm} in {json_path}")
                                if v_norm == phone_number:
                                    logger.info(f"Found user folder '{user_folder}' for phone {phone_number}")
                                    return user_folder
                except Exception as e:
                    logger.warning(f"Error reading {json_path}: {e}")
                    continue
    logger.info(f"No user folder found for phone number: {phone_number}")
    return None

def find_pdf_in_user_folder(user_folder: str) -> Optional[str]:
    user_path = os.path.join(UPLOADS_DIR, user_folder)
    for filename in os.listdir(user_path):
        if filename.lower().endswith('.pdf'):
            return os.path.join(user_path, filename)
    return None

def generate_google_tts(text: str, language_code: str = None) -> str:
    try:
        language_code = (language_code or "en-IN").strip()
        if not language_code:
            language_code = "en-IN"
        logger.info(f"GOOGLE TTS: Using language_code='{language_code}'")
        audio_path = tts_client.generate_speech(
            text=text,
            language_code=language_code,
            voice_name="en-IN-Standard-A",
            speaking_rate=0.9,
            pitch=0.0,
            audio_encoding="MP3"
        )
        return audio_path
    except Exception as e:
        logger.error(f"Error generating Google TTS: {e}")
        return None

def validate_twilio_request():
    if not VALIDATE_REQUESTS:
        return True
    if not TWILIO_AUTH_TOKEN:
        logger.warning("TWILIO_AUTH_TOKEN not set, skipping validation")
        return True
    validator = RequestValidator(TWILIO_AUTH_TOKEN)
    request_url = str(request.url)
    request_data = request.form
    signature = request.headers.get('X-TWILIO-SIGNATURE', '')
    return validator.validate(request_url, request_data, signature)

@app.before_request
def before_request():
    # Disabled for Exotel compatibility
    pass

def background_fetch_and_cache(call_sid, question, detected_lang, user, pdf):
    API = "https://prisoner-craig-lawyers-disabled.trycloudflare.com/ask"
    payload = {
        "question": question,
        "session_id": call_sid,
        "user": user,
        "pdf": pdf
    }
    try:
        logger.info(f"Sending to RAG API: {payload}")
        api_resp = requests.post(API, json=payload, timeout=15)
        logger.info(f"RAG API response status: {api_resp.status_code}")
        if api_resp.status_code == 200:
            rag_ans = api_resp.json().get('answer', '')
            logger.info(f"RAG API answer: {rag_ans}")
            summarized = summarize(rag_ans, target_language=detected_lang)
            logger.info(f"Summarized answer: {summarized}")
        else:
            summarized = "Sorry, I couldn't get an answer right now."
            logger.warning(f"RAG API returned non-200 status: {api_resp.status_code}")
    except Exception as e:
        logger.error(f"Background RAG API error: {e}")
        summarized = "Sorry, I'm having trouble accessing the information right now."

    tts_audio = tts_client.generate_speech(
        text=summarized,
        language_code=detected_lang,
        voice_name='en-IN-Standard-A',
        speaking_rate=0.9,
        pitch=0.0,
        audio_encoding="MP3"
    )

    with answer_cache_lock:
        answer_cache[call_sid] = {
            'text': summarized,
            'audio': tts_audio
        }
    logger.info(f"Cached answer for call_sid {call_sid}: {summarized}")
    
def get_call_parameters():
    """Extract call parameters that work with both Twilio and Exotel"""
    from_number = (
        request.values.get('From') or 
        request.values.get('CallerNumber') or 
        request.values.get('caller_number') or
        request.values.get('FromNumber') or
        ''
    ).strip()
    
    to_number = (
        request.values.get('To') or 
        request.values.get('CalledNumber') or 
        request.values.get('called_number') or
        request.values.get('ToNumber') or
        ''
    ).strip()
    
    call_sid = (
        request.values.get('CallSid') or 
        request.values.get('CallUUID') or 
        request.values.get('CallId') or
        request.values.get('call_uuid') or
        ''
    ) or "default_session"
    
    return from_number, to_number, call_sid

# ============================================
# EXOTEL-COMPATIBLE WEBHOOK ROUTES
# ============================================

@app.route('/voice', methods=['POST', 'GET'])
def voice_webhook():
    from_number, to_number, call_sid = get_call_parameters()

    logger.info(f"Inbound call - CallSid: {call_sid}, From: {from_number}, To: {to_number}")

    user_folder = "default_user"
    pdf_file = "default.pdf"

    with call_session_cache_lock:
        call_session_cache[call_sid] = {
            "user": user_folder,
            "pdf": pdf_file,
            "from_number": from_number,
            "to_number": to_number
        }

    welcome_text = "Hello! Welcome to Swaminarayan University AI Assistant. How can I help you today?"

    xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Gather action="{WEBHOOK_URL}/server-rag" bargein="true" input="speech" language="en-IN" method="POST" speechTimeout="5" timeout="10">
        <Say language="en-IN">{welcome_text}</Say>
    </Gather>
    <Say>I didn't hear anything. Goodbye!</Say>
    <Hangup/>
</Response>'''

    return Response(xml_response, mimetype='text/xml')


@app.route('/server-rag', methods=['POST', 'GET'])
def server_rag():
    rag_question = (
        request.values.get('SpeechResult') or 
        request.values.get('RecordingUrl') or
        request.values.get('digits') or
        ''
    ).strip()

    from_number, to_number, call_sid = get_call_parameters()

    logger.info(f"Speech/Input: {rag_question} (CallSid: {call_sid})")

    with call_session_cache_lock:
        session_info = call_session_cache.get(call_sid, {})

    user_folder = session_info.get("user", "default_user")
    pdf_file = session_info.get("pdf", "default.pdf")

    if not rag_question:
        xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Gather action="{WEBHOOK_URL}/server-rag" bargein="true" input="speech" language="en-IN" method="POST" speechTimeout="5" timeout="10">
        <Say language="en-IN">I didn't hear that. Please ask your question now.</Say>
    </Gather>
    <Say>Thank you for calling. Goodbye!</Say>
    <Hangup/>
</Response>'''
        return Response(xml_response, mimetype='text/xml')

    # Call your RAG API and summarize answer here (as in your code)...

    summarized = "Your summarized answer here"  # Replace with actual summary

    xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say language="en-IN">{summarized}</Say>
    <Gather action="{WEBHOOK_URL}/server-rag" bargein="true" input="speech" language="en-IN" method="POST" speechTimeout="5" timeout="10">
        <Say language="en-IN">Do you have another question?</Say>
    </Gather>
    <Say>Thank you for calling. Goodbye!</Say>
    <Hangup/>
</Response>'''

    return Response(xml_response, mimetype='text/xml')

@app.route('/get-answer', methods=['POST', 'GET'])
def get_answer():
    """Retrieve cached answer and play to user"""
    call_sid = request.values.get('call_sid', 'default_session')
    
    logger.info(f"=== /get-answer called for {call_sid} ===")
    
    with answer_cache_lock:
        answer = answer_cache.pop(call_sid, None)

    with call_session_cache_lock:
        session_info = call_session_cache.get(call_sid, {})

    username = session_info.get("user", "unknown_user")
    from_number = session_info.get("from_number", "unknown")
    to_number = session_info.get("to_number", "unknown")

    if answer:
        logger.info(f"Answer found for {call_sid}: {answer['text']}")
        
        log_user_interaction(
            username=username,
            call_sid=call_sid,
            from_number=from_number,
            to_number=to_number,
            user_speech="N/A",
            intent="N/A",
            bot_response=answer['text']
        )

        if answer['audio']:
            audio_url = f"{WEBHOOK_URL}/static/{os.path.basename(answer['audio'])}"
            play_tag = f"<Play>{audio_url}</Play>"
        else:
            play_tag = f"<Say>{answer['text']}</Say>"
        
        xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Gather action="{WEBHOOK_URL}/server-rag" bargein="true" input="speech" language="en-IN" method="POST" speechTimeout="auto">
        {play_tag}
    </Gather>
    <Redirect>{WEBHOOK_URL}/question</Redirect>
</Response>'''
    else:
        logger.info(f"No answer yet for {call_sid}, redirecting back")
        xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Still fetching your answer, please wait.</Say>
    <Pause length="3"/>
    <Redirect>{WEBHOOK_URL}/get-answer?call_sid={call_sid}</Redirect>
</Response>'''

    return Response(xml_response, mimetype='text/xml')

@app.route('/question', methods=['GET', 'POST'])
def get_question():
    """Ask if user has another question"""
    logger.info("=== /question called ===")
    
    xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Gather action="{WEBHOOK_URL}/server-rag" bargein="true" input="speech" language="en-IN" method="POST" speechTimeout="auto" timeout="10">
        <Say>Do you have another question? Please ask now.</Say>
    </Gather>
    <Redirect>{WEBHOOK_URL}/no-response</Redirect>
</Response>'''
    
    return Response(xml_response, mimetype='text/xml')

@app.route('/no-response', methods=['POST', 'GET'])
def no_response():
    """Handle timeout/no response"""
    logger.info("=== /no-response called ===")
    
    xml_response = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Thank you for talking with us. We will call you later. Goodbye!</Say>
    <Hangup/>
</Response>'''
    
    return Response(xml_response, mimetype='text/xml')

# ============================================
# LEGACY TWILIO ROUTES (Keep for compatibility)
# ============================================

@app.route('/handle-recording', methods=['POST'])
def handle_recording():
    try:
        recording_url = request.values.get('RecordingUrl', '')
        call_sid = request.values.get('CallSid', 'unknown')
        from_number = request.values.get('From', 'unknown')
        to_number = request.values.get('To', 'unknown')

        with call_session_cache_lock:
            session_info = call_session_cache.get(call_sid, {})

        username = session_info.get("user", "unknown_user")
        from_number = session_info.get("from_number", from_number)
        to_number = session_info.get("to_number", to_number)

        if not recording_url:
            logger.error("No RecordingUrl provided")
            resp = VoiceResponse()
            resp.say("Sorry, I didn't receive your recording. Please try again.", voice='alice')
            resp.redirect('/voice')
            return Response(str(resp), mimetype='text/xml')

        if not recording_url.endswith('.wav'):
            recording_url += '.wav'

        logger.info(f"Downloading recording: {recording_url}")
        audio_response = requests.get(recording_url)
        audio_bytes = audio_response.content
        logger.info(f"Downloaded {len(audio_bytes)} bytes")

        stt_result = transcribe_with_language_detection(audio_bytes)

        if stt_result:
            transcript = stt_result['text']
            detected_lang = stt_result.get('language', 'en-IN')
            confidence = stt_result.get('confidence', 0.0)
        else:
            transcript = ''
            detected_lang = 'en-IN'

        logger.info(f"Google STT: transcript='{transcript}', lang={detected_lang}, confidence={confidence:.2f}")

        if not transcript.strip():
            log_user_interaction(username, call_sid, from_number, to_number, "", "N/A", "Could not understand user")
            resp = VoiceResponse()
            resp.say("Sorry, I couldn't understand you. Please try again.", voice='alice')
            resp.redirect('/voice')
            return Response(str(resp), mimetype='text/xml')

        API = "https://prisoner-craig-lawyers-disabled.trycloudflare.com/ask"
        try:
            api_resp = requests.post(API, json={'question': transcript, 'session_id': 'user123'}, timeout=10)
            if api_resp.status_code == 200:
                rag_answer = api_resp.json().get('answer', 'Sorry, I could not find an answer.')
                summarize_ans = summarize(rag_answer, target_language=detected_lang)
                logger.info(f"RAG answer: {summarize_ans}")
            else:
                summarize_ans = "I couldn't get an answer right now. Please try again later."
        except Exception as e:
            logger.error(f"RAG API error: {e}")
            summarize_ans = "There was an error. Please try again."

        log_user_interaction(username, call_sid, from_number, to_number, transcript, "N/A", summarize_ans)

        voice_map = {
            'en-IN': 'en-IN-Standard-A',
            'en-US': 'en-US-Standard-A',
            'hi-IN': 'hi-IN-Standard-A',
            'gu-IN': 'gu-IN-Standard-A'
        }
        tts_voice = voice_map.get(detected_lang, 'en-IN-Standard-A')

        answer_audio = tts_client.generate_speech(
            text=summarize_ans,
            language_code=detected_lang,
            voice_name=tts_voice,
            speaking_rate=0.9,
            pitch=0.0,
            audio_encoding="MP3"
        )

        resp = VoiceResponse()
        if answer_audio:
            resp.play(answer_audio)
            logger.info(f"Playing TTS audio: {answer_audio}")
        else:
            resp.say(summarize_ans, voice='alice')

        gather = Gather(
            input='speech',
            action='/server-rag',
            method='POST',
            barge_in=True
        )
        resp.append(gather)
        resp.redirect('/question')
        return Response(str(resp), mimetype='text/xml')

    except Exception as e:
        logger.error(f"handle_recording error: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        resp = VoiceResponse()
        resp.say("There was an error processing your request. Please try again.", voice='alice')
        resp.redirect('/voice')
        return Response(str(resp), mimetype='text/xml')

@app.route('/generate', methods=['POST'])
def answer():
    speech = request.values.get('SpeechResult', '')
    call_sid = request.values.get('CallSid', 'unknown')
    from_number = request.values.get('From', 'unknown')
    to_number = request.values.get('To', 'unknown')
    username = "unknown_user"

    logger.info(f"User input Speech: {speech}")

    response = VoiceResponse()

    try:
        gen = generate_speech(speech)

        log_user_interaction(username, call_sid, from_number, to_number, speech, "N/A", "Generated speech response")

        gather = Gather(
            input='speech',
            action='/server-rag',
            method='POST',
            barge_in=True
        )
        gather.play(gen)
        response.append(gather)
    except Exception as e:
        logger.error(f"Error generating speech: {e}")
        gather = Gather(
            input='speech',
            action='/server-rag',
            method='POST',
            barge_in=True
        )
        gather.say("Sorry, I couldn't generate a response. Please try again.", voice='alice')
        response.append(gather)

    response.redirect('/question')
    return Response(str(response), mimetype='text/xml')

@app.route('/status', methods=['POST'])
def call_status():
    """Handle call status updates from Twilio"""
    try:
        call_sid = request.values.get('CallSid')
        call_status_value = request.values.get('CallStatus')
        call_duration = request.values.get('CallDuration')
        
        if call_sid:
            call_status_cache[call_sid] = {
                'status': call_status_value,
                'duration': int(call_duration) if call_duration else None,
                'last_update': datetime.utcnow().isoformat()
            }
        
        logger.info(
            f"Call Status Update - SID: {call_sid}, "
            f"Status: {call_status_value}, "
            f"Duration: {call_duration} seconds"
        )
        
        return Response('', mimetype='text/plain', status=200)
        
    except Exception as e:
        logger.error(f"Error in status callback: {str(e)}")
        return Response('', mimetype='text/plain', status=200)

# ============================================
# UTILITY ROUTES
# ============================================

@app.route('/static/<filename>')
def serve_static(filename):
    """Serve static audio files generated by Google TTS"""
    logger.info(f"Serving static file: {filename}")
    try:
        return send_from_directory('static', filename, mimetype='audio/mpeg')
    except Exception as e:
        logger.error(f"Error serving static file {filename}: {e}")
        return jsonify({"error": "File not found"}), 404

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "webhook_url": WEBHOOK_URL
    })

@app.route('/test-webhook', methods=['POST', 'GET'])
def test_webhook():
    """Test endpoint to verify webhook is accessible"""
    logger.info("=== Test Webhook Called ===")
    logger.info(f"Method: {request.method}")
    logger.info(f"Headers: {dict(request.headers)}")
    logger.info(f"Form data: {dict(request.form)}")
    logger.info(f"Values: {dict(request.values)}")
    logger.info(f"JSON: {request.get_json(silent=True)}")
    
    from_number, to_number, call_sid = get_call_parameters()
    
    return jsonify({
        "status": "success",
        "message": "Webhook is accessible",
        "received_parameters": {
            "call_sid": call_sid,
            "from_number": from_number,
            "to_number": to_number,
            "all_values": dict(request.values),
            "all_form": dict(request.form)
        },
        "timestamp": datetime.utcnow().isoformat()
    })

# ============================================
# CALL CONTROL ROUTES
# ============================================

@app.route('/call-control', methods=['GET'])
def call_control_page():
    """Serve the call control frontend page"""
    return send_file('call_control.html')

@app.route('/make-call', methods=['POST'])
def make_call():
    """Make a call using Twilio API"""
    try:
        if not twilio_client:
            return jsonify({"error": "Twilio client not initialized. Check your environment variables."}), 500
        
        if not WEBHOOK_URL:
            return jsonify({"error": "WEBHOOK_URL environment variable is not set."}), 500
        
        data = request.get_json()
        to_number = data.get('to_number')
        
        if not to_number:
            return jsonify({"error": "to_number is required"}), 400
        
        webhook_url = WEBHOOK_URL.rstrip('/')
        
        call = twilio_client.calls.create(
            url=f"{webhook_url}/voice",
            from_=TWILIO_FROM_NUMBER,
            to=to_number,
            status_callback=f"{webhook_url}/status",
            status_callback_event=['initiated', 'ringing', 'answered', 'completed']
        )
        
        call_status_cache[call.sid] = {
            'status': 'initiated',
            'to_number': to_number,
            'from_number': TWILIO_FROM_NUMBER,
            'start_time': datetime.utcnow().isoformat(),
            'duration': None
        }
        
        logger.info(f"Call initiated via frontend: {call.sid} to {to_number}")
        
        return jsonify({
            "call_sid": call.sid,
            "status": "initiated",
            "to_number": to_number,
            "from_number": TWILIO_FROM_NUMBER
        }), 200
        
    except Exception as e:
        logger.error(f"Error making call: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/call-status/<call_sid>', methods=['GET'])
def get_call_status(call_sid):
    """Get the status of a call"""
    try:
        if call_sid in call_status_cache:
            cached_status = call_status_cache[call_sid]
            return jsonify({
                "call_sid": call_sid,
                "status": cached_status['status'],
                "duration": cached_status.get('duration'),
                "to_number": cached_status.get('to_number'),
                "from_number": cached_status.get('from_number')
            }), 200
        
        if twilio_client:
            try:
                call = twilio_client.calls(call_sid).fetch()
                duration = int(call.duration) if call.duration else None
                
                call_status_cache[call_sid] = {
                    'status': call.status,
                    'duration': duration,
                    'to_number': call.to,
                    'from_number': call.from_
                }
                
                return jsonify({
                    "call_sid": call_sid,
                    "status": call.status,
                    "duration": duration,
                    "to_number": call.to,
                    "from_number": call.from_
                }), 200
            except Exception as e:
                logger.warning(f"Could not fetch call status from Twilio: {e}")
                return jsonify({"error": "Call not found"}), 404
        
        return jsonify({"error": "Call not found"}), 404
        
    except Exception as e:
        logger.error(f"Error getting call status: {e}")
        return jsonify({"error": str(e)}), 500

# ============================================
# LOGGING HELPER
# ============================================

def log_user_interaction(username, call_sid, from_number, to_number, user_speech, intent, bot_response):
    safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
    log_dir = os.path.join('Logs', safe_username)
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{safe_username}.log")
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    log_entry = (
        f"--------------------------------------------------\n"
        f"[{now}]\n"
        f"CallSid: {call_sid}\n"
        f"From Number: {from_number}\n"
        f"To Number: {to_number}\n"
        f"User Speech: {user_speech}\n"
        f"Detected Intent: {intent}\n"
        f"Bot Response: {bot_response}\n"
        f"--------------------------------------------------\n\n"
    )
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(log_entry)

# ============================================
# FILE UPLOAD ROUTES
# ============================================

@app.route('/test_demo/<username>/add', methods=['POST'])
def add_test_phone_number(username):
    safe_log('info', f"API HIT: /test_demo/{username}/add - POST request")
    try:
        data = request.get_json()
        phone_number = data.get('phone_number')
        if not phone_number:
            return jsonify({"success": False, "message": "Phone number is required"}), 400

        call_info = {
            "phone_number": phone_number,
            "from": data.get('from'),
            "category": data.get('category'),
            "username": username,
            "userId": data.get('userId'),
            "userEmail": data.get('userEmail'),
            "callMode": data.get('callMode', 'normal'),
            "source": data.get('source', 'direct_call'),
            "initiatedAt": data.get('initiatedAt'),
            "executedAt": data.get('executedAt'),
            "scheduledCallId": data.get('scheduledCallId'),
            "user": data.get('user', {}),
            "elevenLabsConfig": data.get('elevenLabsConfig', {})
        }

        safe_log('info', f"Received call data: {json.dumps(call_info, indent=2)}")

        safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
        test_pend_dir = os.path.join('test_pend', safe_username)
        os.makedirs(test_pend_dir, exist_ok=True)

        test_pend_file = os.path.join(test_pend_dir, "pending.json")
        pending_calls = []
        if os.path.exists(test_pend_file):
            with open(test_pend_file, 'r') as f:
                try:
                    pending_calls = json.load(f)
                except json.JSONDecodeError:
                    pending_calls = []

        if pending_calls and isinstance(pending_calls[0], str):
            pending_calls = [{"phone_number": num, "legacy": True} for num in pending_calls]

        call_info["addedAt"] = datetime.now().isoformat()
        pending_calls.append(call_info)

        with open(test_pend_file, 'w') as f:
            json.dump(pending_calls, f, indent=2)

        if call_info.get('scheduledCallId'):
            metadata_file = os.path.join(test_pend_dir, f"call_{call_info['scheduledCallId']}.json")
        else:
            metadata_file = os.path.join(test_pend_dir, f"call_{len(pending_calls)}.json")

        with open(metadata_file, 'w') as f:
            json.dump(call_info, f, indent=2)

        response_data = {
            "success": True,
            "message": f"Call data for {phone_number} added successfully",
            "call_data": {
                "phone_number": phone_number,
                "username": username,
                "category": call_info.get('category'),
                "callMode": call_info.get('callMode'),
                "source": call_info.get('source'),
                "scheduledCallId": call_info.get('scheduledCallId'),
                "total_pending": len(pending_calls)
            }
        }

        if call_info.get('elevenLabsConfig'):
            response_data["call_data"]["elevenLabsEnabled"] = True
            response_data["call_data"]["voiceId"] = call_info['elevenLabsConfig'].get('voiceId')

        safe_log('info', f"Successfully added call data for {phone_number}")
        return jsonify(response_data)

    except Exception as e:
        safe_log('error', f"Error in add_test_phone_number: {str(e)}")
        return jsonify({"success": False, "message": f"Error processing request: {str(e)}"}), 500

@app.route('/upload', methods=['POST'])
def upload_file():
    safe_log('info', "API HIT: /upload - POST request")
    import glob
    file = request.files.get('file')
    username = request.form.get('username')
    category = request.form.get('category')
    filename = request.form.get('filename') or (file.filename if file else None)

    safe_log('info', f"Upload request - File: {file}, Username: {username}, Category: {category}, Filename: {filename}")

    if not file or not username or not category or not filename:
        safe_log('error', f"Missing parameters")
        return jsonify({"success": False, "message": "Missing required parameters."}), 400

    safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
    save_dir = os.path.join(UPLOADS_DIR, safe_username)
    os.makedirs(save_dir, exist_ok=True)

    for f in glob.glob(os.path.join(save_dir, '*.pdf')):
        os.remove(f)
        safe_log('info', f"Removed old PDF: {f}")

    save_path = os.path.join(save_dir, filename)

    if os.path.exists(save_path):
        os.remove(save_path)

    try:
        file.save(save_path)
        safe_log('info', f"File saved successfully: {save_path}")

        if os.path.exists(save_path):
            file_size = os.path.getsize(save_path)
            safe_log('info', f"File verified - Size: {file_size} bytes")
        else:
            safe_log('error', f"File was not saved properly: {save_path}")
            return jsonify({"success": False, "message": "File was not saved properly"}), 500

    except Exception as e:
        safe_log('error', f"Error saving file: {str(e)}")
        return jsonify({"success": False, "message": f"Error saving file: {str(e)}"}), 500

    return jsonify({"success": True, "message": "File uploaded", "path": save_path})

@app.route('/upload-csv', methods=['POST'])
def upload_csv():
    safe_log('info', "API HIT: /upload-csv - POST request")
    import glob
    file = request.files.get('file')
    username = request.form.get('username')
    if not file or not username or file.filename == '':
        return jsonify({'success': False, 'message': 'Missing required parameters.'}), 400

    safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
    user_csv_dir = os.path.join('upload-csv', safe_username)
    os.makedirs(user_csv_dir, exist_ok=True)
    user_json_dir = os.path.join('uploads', safe_username)
    os.makedirs(user_json_dir, exist_ok=True)

    for f in glob.glob(os.path.join(user_csv_dir, '*.csv')):
        os.remove(f)
    for f in glob.glob(os.path.join(user_json_dir, '*.json')):
        filename = os.path.basename(f)
        if not filename.startswith('messages.') and not filename.startswith('phone_to_pdf.'):
            os.remove(f)

    csv_filename = file.filename
    csv_path = os.path.join(user_csv_dir, csv_filename)
    json_filename = os.path.splitext(csv_filename)[0] + '.json'
    json_path = os.path.join(user_json_dir, json_filename)

    file.save(csv_path)

    data = []
    try:
        with open(csv_path, 'r', encoding='utf-8') as csvfile:
            all_lines = csvfile.readlines()
            filtered_lines = [line for line in all_lines if line.strip() and not line.strip().startswith('#')]
            if not filtered_lines:
                return jsonify({'success': False, 'message': 'CSV file is empty or only contains comments.'}), 400
            csv_content = ''.join(filtered_lines)
            csv_string_io = StringIO(csv_content)
            reader = csv.DictReader(csv_string_io)
            for row in reader:
                clean_row = {}
                for key, value in row.items():
                    if key and key.strip():
                        clean_key = key.strip()
                        clean_value = str(value).strip() if value else ""
                        if clean_key.lower() == 'phonenumber':
                            if not clean_value.startswith('+91'):
                                clean_value = '+91' + clean_value.lstrip('0').replace(' ', '')
                        clean_row[clean_key] = clean_value
                if clean_row:
                    data.append(clean_row)
        with open(json_path, 'w', encoding='utf-8') as jsonfile:
            json.dump(data, jsonfile, indent=2)
        return jsonify({'success': True, 'message': f'File uploaded and converted successfully', 'csv_path': csv_path, 'json_path': json_path})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/message', methods=['POST'])
def upload_messages():
    logging.info("API HIT: /message - POST request")
    try:
        data = request.get_json()
        username = data.get('username')
        greeting_message = data.get('greetingMessage')
        end_message = data.get('endMessage')

        if not username or not greeting_message or not end_message:
            return jsonify({
                "success": False,
                "message": "Missing required parameters"
            }), 400

        safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
        user_dir = os.path.join('uploads', safe_username)
        os.makedirs(user_dir, exist_ok=True)

        if isinstance(greeting_message, list):
            greeting_message = greeting_message[0] if greeting_message else ""
        if isinstance(end_message, list):
            end_message = end_message[0] if end_message else ""

        messages_data = {
            "username": username,
            "greetingMessage": greeting_message,
            "endMessage": end_message,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        messages_file = os.path.join(user_dir, 'messages.json')
        with open(messages_file, 'w', encoding='utf-8') as f:
            json.dump(messages_data, f, indent=2, ensure_ascii=False)

        logging.info(f"Messages saved for user {username}")

        return jsonify({
            "success": True,
            "message": f"Messages uploaded successfully",
            "file_path": messages_file
        })

    except Exception as e:
        logging.error(f"Error uploading messages: {str(e)}")
        return jsonify({
            "success": False,
            "message": f"Error: {str(e)}"
        }), 500

@app.route('/get-log/<username>', methods=['GET'])
def get_user_log(username):
    safe_log('info', f"API HIT: /get-log/{username}")
    safe_username = "".join(c if c.isalnum() or c in "-_" else "_" for c in username)
    log_path = os.path.join('Logs', safe_username, f"{safe_username}.log")
    if not os.path.exists(log_path):
        return jsonify({"success": False, "message": "Log file not found."}), 404
    return send_file(log_path, as_attachment=True)

# ============================================
# BULK CALLING ROUTES
# ============================================

def looks_like_phone_number(val):
    if not isinstance(val, str):
        return False
    val = val.strip()
    return bool(re.match(r'^(\+\d{10,}|\d{10,})$', val))

@app.route('/call-users', methods=['GET'])
def call_users_page():
    """Show a page listing users and their PDFs with a Call Now button"""
    users = []
    if not os.path.exists(UPLOADS_DIR):
        return "Uploads directory not found", 500

    for user_folder in os.listdir(UPLOADS_DIR):
        user_path = os.path.join(UPLOADS_DIR, user_folder)
        if not os.path.isdir(user_path):
            continue

        pdf_file = next((f for f in os.listdir(user_path) if f.lower().endswith('.pdf')), None)
        if not pdf_file:
            continue

        json_files = [f for f in os.listdir(user_path) if f.lower().endswith('.json') and f.lower() != 'messages.json']
        if not json_files:
            continue
        phone_json_file = json_files[0]

        users.append({
            'user': user_folder,
            'pdf': pdf_file,
            'phone_json': phone_json_file
        })

    return render_template('call_users.html', users=users)

@app.route('/make-calls', methods=['POST'])
def make_calls():
    data = request.get_json()
    user_folder = data.get('user')
    pdf_file = data.get('pdf')

    user_path = os.path.join(UPLOADS_DIR, user_folder)
    json_files = [f for f in os.listdir(user_path) if f.endswith('.json') and f != 'messages.json']
    if not json_files:
        return jsonify({"error": "No phone JSON file found"}), 404

    phone_json_path = os.path.join(user_path, json_files[0])
    with open(phone_json_path, 'r') as f:
        phone_data = json.load(f)

    numbers = []
    for entry in phone_data:
        if isinstance(entry, dict):
            ph = entry.get('phonenumber') or entry.get('phone_number') or entry.get('phoneNumber')
            if ph:
                numbers.append(ph)

    results = []
    for number in numbers:
        try:
            call = twilio_client.calls.create(
                to=number,
                from_=TWILIO_FROM_NUMBER,
                url=f"{WEBHOOK_URL}/voice?user={user_folder}&pdf={pdf_file}"
            )
            results.append({"number": number, "call_sid": call.sid, "status": "initiated"})
        except Exception as e:
            results.append({"number": number, "error": str(e)})

    return jsonify(results)

# ============================================
# START SERVER
# ============================================

if __name__ == '__main__':
    logger.info("=" * 60)
    logger.info("🚀 Starting Exotel-Compatible Webhook Server")
    logger.info("=" * 60)
    logger.info(f"Server URL: http://localhost:8008")
    logger.info(f"Webhook URL: {WEBHOOK_URL}")
    logger.info(f"Exotel Voice Endpoint: {WEBHOOK_URL}/voice")
    logger.info("=" * 60)
    logger.info("📝 Make sure to:")
    logger.info("1. Expose this server using ngrok: ngrok http 8008")
    logger.info("2. Update WEBHOOK_URL in .env with your ngrok URL")
    logger.info("3. Set Exotel flow Primary URL to: <ngrok-url>/voice")
    logger.info("=" * 60)
    
    app.run(
        debug=True,
        host='0.0.0.0',
        port=8008,
        ssl_context=None
    )
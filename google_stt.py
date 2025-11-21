"""
Google Cloud Speech-to-Text Integration
======================================

This module provides Google Cloud Speech-to-Text capabilities for better
multi-language speech recognition, especially for Hindi and Gujarati.
"""

import os
import logging
import tempfile
from typing import Optional, Dict, Any
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class GoogleSTT:
    """Google Cloud Speech-to-Text client for multi-language recognition."""
    
    def __init__(self):
        """Initialize Google Cloud STT client."""
        self.stt_client = None
        self.setup_google_stt()
        
        # Language codes for Google STT
        self.language_codes = {
            'en': 'en-US',
            'hi': 'hi-IN',
            'gu': 'gu-IN',
            'bn': 'bn-IN',
            'ta': 'ta-IN',
            'te': 'te-IN',
            'mr': 'mr-IN',
            'pa': 'pa-IN'
        }
        
        logger.info("Google STT system initialized")
    
    def setup_google_stt(self):
        """Setup Google Cloud Speech-to-Text client."""
        try:
            # Set Google Cloud credentials if service account key exists
            if os.path.exists("service-account-key.json"):
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "./service-account-key.json"
                logger.info("Google Cloud STT credentials found and set")
            
            from google.cloud import speech
            self.stt_client = speech.SpeechClient()
            logger.info("Google Cloud STT initialized successfully")
            
        except Exception as e:
            logger.warning(f"Google Cloud STT setup failed: {e}")
            logger.info("Will use Twilio STT as fallback")
            self.stt_client = None
    
    def transcribe_audio(self, audio_data: bytes, language_code: str = 'en-US') -> Optional[str]:
        """
        Transcribe audio using Google Cloud Speech-to-Text.
        
        Args:
            audio_data: Raw audio data (bytes)
            language_code: Language code for recognition (e.g., 'en-US', 'hi-IN', 'gu-IN')
        
        Returns:
            Transcribed text or None if failed
        """
        if not self.stt_client:
            logger.warning("Google STT client not available")
            return None
            
        try:
            from google.cloud import speech
            
            # Create audio object
            audio = speech.RecognitionAudio(content=audio_data)
            
            # Configure recognition
            config = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,  # WAV files use LINEAR16
                sample_rate_hertz=8000,  # Standard for phone calls
                language_code=language_code,
                enable_automatic_punctuation=True,
                enable_word_time_offsets=False,
                model='phone_call',  # Optimized for phone calls
                use_enhanced=True  # Use enhanced models
            )
            
            logger.info(f"Google STT config: encoding=LINEAR16, sample_rate=8000, language={language_code}")
            
            # Perform transcription
            response = self.stt_client.recognize(config=config, audio=audio)
            
            logger.info(f"Google STT response received: {len(response.results) if response.results else 0} results")
            
            # Extract transcribed text
            if response.results:
                transcript = response.results[0].alternatives[0].transcript
                confidence = response.results[0].alternatives[0].confidence
                logger.info(f"Google STT transcript: '{transcript}' (confidence: {confidence:.2f})")
                return transcript
            else:
                logger.warning("No transcription results from Google STT")
                return None
                
        except Exception as e:
            logger.error(f"Google STT transcription failed: {e}")
            import traceback
            logger.error(f"Full traceback: {traceback.format_exc()}")
            return None
    
    def transcribe_with_language_detection(self, audio_data: bytes) -> Optional[Dict[str, Any]]:
        """
        Transcribe audio with automatic language detection.
        
        Args:
            audio_data: Raw audio data (bytes)
        
        Returns:
            Dictionary with 'text' and 'language' or None if failed
        """
        if not self.stt_client:
            logger.warning("Google STT client not available")
            return None
            
        try:
            from google.cloud import speech
            
            # Create audio object
            audio = speech.RecognitionAudio(content=audio_data)
            
            # Configure recognition with language detection - optimized for Hinglish
            config = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,  # WAV files use LINEAR16
                sample_rate_hertz=8000,  # Standard for phone calls
                language_code='hi-IN',  # Primary language (Hindi for Hinglish)
                alternative_language_codes=['en-IN', 'gu-IN', 'bn-IN', 'ta-IN', 'te-IN', 'mr-IN', 'pa-IN'],
                enable_automatic_punctuation=True,
                model='phone_call',  # Use phone call model for better recognition
                use_enhanced=True,
                enable_word_confidence=True,  # Get word-level confidence
                max_alternatives=3  # Get multiple alternatives
            )
            
            # Perform transcription
            response = self.stt_client.recognize(config=config, audio=audio)
            
            # Extract results with multiple alternatives
            if response.results:
                result = response.results[0]
                
                # Get the best alternative
                best_alternative = result.alternatives[0]
                transcript = best_alternative.transcript
                confidence = best_alternative.confidence
                language_code = result.language_code
                
                # Log all alternatives for debugging
                logger.info(f"Google STT alternatives:")
                for i, alt in enumerate(result.alternatives):
                    logger.info(f"  {i+1}. '{alt.transcript}' (confidence: {alt.confidence:.2f})")
                
                logger.info(f"Selected: '{transcript}' (language: {language_code}, confidence: {confidence:.2f})")
                
                return {
                    'text': transcript,
                    'language': language_code,
                    'confidence': confidence,
                    'alternatives': [alt.transcript for alt in result.alternatives]
                }
            else:
                logger.warning("No transcription results from Google STT")
                return None
                
        except Exception as e:
            logger.error(f"Google STT transcription with language detection failed: {e}")
            return None

# Create global instance
google_stt = GoogleSTT()

def transcribe_audio(audio_data: bytes, language_code: str = 'en-US') -> Optional[str]:
    """Convenience function for audio transcription."""
    return google_stt.transcribe_audio(audio_data, language_code)

def transcribe_with_language_detection(audio_data: bytes) -> Optional[Dict[str, Any]]:
    """Convenience function for transcription with language detection."""
    return google_stt.transcribe_with_language_detection(audio_data) 
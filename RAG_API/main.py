import utils.transport
import utils.session
from json import load
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import os
from rag_system import RAGSystem
from threading import Lock
from fastapi import Query
from dotenv import load_dotenv

app = FastAPI()
load_dotenv() 

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or "YOUR_API_KEY"
print("GOOGLE_API_KEY:", os.getenv("GOOGLE_API_KEY"))

rag_cache = {}
cache_lock = Lock()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))  # one level up from RAG_API
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")

def get_rag_system(user: str, pdf: str):
    key = f"{user}/{pdf}"
    with cache_lock:
        if key in rag_cache:
            return rag_cache[key]
        pdf_path = os.path.join(UPLOADS_DIR, user, pdf)
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF not found at {pdf_path}")
        rag = RAGSystem(pdf_path=pdf_path, google_api_key=GOOGLE_API_KEY)
        rag_cache[key] = rag
        return rag

class QuestionRequest(BaseModel):
    question: str
    session_id: str = None
    user: str
    pdf: str

class AnswerResponse(BaseModel):
    answer: str
    session_id: str = None

@app.post("/ask", response_model=AnswerResponse)
async def ask_question(request: QuestionRequest):
    try:
        rag_system = get_rag_system(request.user, request.pdf)
        answer = rag_system.ask_question(request.question)
        return AnswerResponse(answer=answer, session_id=request.session_id)
    except Exception as e:
        import traceback
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/test-pdf")
async def test_pdf(user: str = Query(...), pdf: str = Query(...)):
    pdf_path = os.path.join(UPLOADS_DIR, user, pdf)
    if os.path.exists(pdf_path):
        size = os.path.getsize(pdf_path)
        return {"message": "PDF found", "path": pdf_path, "size_bytes": size}
    else:
        return {"error": "PDF not found", "path": pdf_path}

@app.get("/extract-text")
async def extract_text(user: str = Query(...), pdf: str = Query(...)):
    pdf_path = os.path.join(UPLOADS_DIR, user, pdf)
    try:
        if not os.path.exists(pdf_path):
            return {"error": "PDF not found", "path": pdf_path}
        rag = RAGSystem(pdf_path=pdf_path, google_api_key=GOOGLE_API_KEY)
        text = rag.extract_text_from_pdf(pdf_path)
        return {"extracted_text_length": len(text), "sample_text": text[:500]}
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        print(f"Error extracting text:\n{tb}")
        return {"error": str(e), "traceback": tb}

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=6002)
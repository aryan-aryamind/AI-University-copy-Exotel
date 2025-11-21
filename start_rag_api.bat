@echo off
echo Starting RAG API Server on port 6002...
cd /d "%~dp0RAG_API"
..\venv\Scripts\python -m uvicorn main:app --host 0.0.0.0 --port 6002 --reload
pause


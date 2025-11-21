import requests

# Example request
response = requests.post(
    "https://f52e1902d1d0.ngrok-free.app/ask",
    json={"question": "fees in btech?", "session_id": "user123"}

)

print(response.json())
# {"answer": "The document discusses...", "session_id": "user123"}
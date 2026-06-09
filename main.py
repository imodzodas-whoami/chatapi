import os
import json
import random
import requests
from typing import Dict
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="RN-Chat Cloud API Pro Corrected")

# Танзимоти CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Танзимоти JSONbin
JSONBIN_API_KEY = os.getenv("JSONBIN_API_KEY", "$2a$10$/1gUIQBIPESAhtmjnuXnqOnVxafBIgGx6hpvTInzKLaRql5BSVzJm")
JSONBIN_BIN_ID = os.getenv("JSONBIN_BIN_ID", "6a26a677da38895dfe99526a")

LOCAL_DB_FILE = "chat_pro_db.json"
use_jsonbin = bool(JSONBIN_API_KEY and JSONBIN_BIN_ID)

# ФУНКСИЯИ ИСЛОҲШУДАИ ХОНДАНИ МАЪЛУМОТ (БЕ ХАТОГИИ FILENOTFOUND)
def load_data() -> dict:
    if use_jsonbin:
        url = f"https://api.jsonbin.io/v3/b/{JSONBIN_BIN_ID}/latest"
        headers = {"X-Master-Key": JSONBIN_API_KEY}
        try:
            res = requests.get(url, headers=headers)
            if res.status_code == 200:
                return res.json().get("record", {"users": {}, "messages": []})
            else:
                print(f"Огоҳӣ: JSONbin ҷавоб надод (Код {res.status_code}). Гузариш ба базаи маҳаллӣ...")
        except Exception as e:
            print(f"Хатогии пайваст ба JSONbin: {e}. Гузариш ба базаи маҳаллӣ...")
    
    # Агар ба файли маҳаллӣ гузарем ва он вуҷуд надошта бошад, онро худкор месозем
    if not os.path.exists(LOCAL_DB_FILE):
        with open(LOCAL_DB_FILE, "w", encoding="utf-8") as f:
            json.dump({"users": {}, "messages": []}, f, ensure_ascii=False, indent=4)
            print(f"✅ Файли маҳаллии {LOCAL_DB_FILE} сохта шуд.")
    
    with open(LOCAL_DB_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            # Агар файл вайрон шуда бошад
            return {"users": {}, "messages": []}

def save_data(data: dict):
    if use_jsonbin:
        url = f"https://api.jsonbin.io/v3/b/{JSONBIN_BIN_ID}"
        headers = {
            "X-Master-Key": JSONBIN_API_KEY,
            "Content-Type": "application/json"
        }
        try:
            requests.put(url, headers=headers, json=data)
            return
        except Exception as e:
            print(f"Хатогии сабт дар JSONbin: {e}. Сабт дар файли маҳаллӣ...")
            
    with open(LOCAL_DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "Иддаонопазир"

class RegisterModel(BaseModel):
    first_name: str
    last_name: str
    username: str

class LoginModel(BaseModel):
    user_id: str
    pin: str

class ClearChatModel(BaseModel):
    user_id: str
    peer_id: str

class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, user_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[user_id] = websocket

    def disconnect(self, user_id: str):
        if user_id in self.active_connections:
            del self.active_connections[user_id]

    async def broadcast_to_peers(self, message: dict, sender_id: str, receiver_id: str):
        if receiver_id in self.active_connections:
            await self.active_connections[receiver_id].send_json(message)
        if sender_id in self.active_connections:
            await self.active_connections[sender_id].send_json(message)

manager = ConnectionManager()

@app.post("/api/register")
def register(user_data: RegisterModel, request: Request):
    db = load_data()
    while True:
        new_id = "9" + "".join([str(random.randint(0, 9)) for _ in range(8)])
        if new_id not in db["users"]:
            break
            
    new_pin = "".join([str(random.randint(0, 9)) for _ in range(6)])
    ip_address = get_client_ip(request)
    
    db["users"][new_id] = {
        "id": new_id,
        "pin": new_pin,  
        "first_name": user_data.first_name,
        "last_name": user_data.last_name,
        "username": user_data.username,
        "registered_ip": ip_address,  
        "last_login_ip": ip_address   
    }
    save_data(db)
    return db["users"][new_id]

@app.post("/api/login")
def login(login_data: LoginModel, request: Request):
    db = load_data()
    u_id = login_data.user_id
    u_pin = login_data.pin
    
    if u_id in db["users"] and db["users"][u_id].get("pin") == u_pin:
        ip_address = get_client_ip(request)
        db["users"][u_id]["last_login_ip"] = ip_address  
        save_data(db)
        return db["users"][u_id]
        
    raise HTTPException(status_code=401, detail="Шумора ё Рамзи махфии 6-рақама нодуруст аст")

@app.get("/api/users")
def get_users():
    db = load_data()
    return [{"id": u["id"], "first_name": u["first_name"], "last_name": u["last_name"], "username": u["username"]} for u in db["users"].values()]

@app.get("/api/messages/{u_id}/{peer_id}")
def get_messages(u_id: str, peer_id: str):
    db = load_data()
    return [m for m in db["messages"] if (m["sender"] == u_id and m["receiver"] == peer_id) or (m["sender"] == peer_id and m["receiver"] == u_id)]

@app.post("/api/messages/clear")
def clear_chat(data: ClearChatModel):
    db = load_data()
    u_id = data.user_id
    p_id = data.peer_id
    db["messages"] = [
        m for m in db["messages"] 
        if not ((m["sender"] == u_id and m["receiver"] == p_id) or (m["sender"] == p_id and m["receiver"] == u_id))
    ]
    save_data(db)
    return {"status": "success"}

@app.websocket("/ws/{user_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: str):
    await manager.connect(user_id, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            event_type = data.get("type", "message")
            
            if event_type == "message":
                msg_id = "".join([str(random.randint(0, 9)) for _ in range(12)])
                receiver_id = data.get("receiver")
                text = data.get("text")
                
                if receiver_id and text:
                    db = load_data()
                    message_entry = {
                        "msg_id": msg_id,
                        "sender": user_id,
                        "receiver": receiver_id,
                        "text": text,
                        "timestamp": data.get("timestamp", ""),
                        "destruct": data.get("destruct", False),
                        "destruct_time": data.get("destruct_time", 0)
                    }
                    db["messages"].append(message_entry)
                    save_data(db)
                    
                    await manager.broadcast_to_peers(
                        {"type": "message", "data": message_entry}, 
                        user_id, 
                        receiver_id
                    )
            elif event_type == "delete":
                msg_id = data.get("msg_id")
                receiver_id = data.get("receiver")
                db = load_data()
                db["messages"] = [m for m in db["messages"] if m.get("msg_id") != msg_id]
                save_data(db)
                await manager.broadcast_to_peers(
                    {"type": "delete", "msg_id": msg_id},
                    user_id,
                    receiver_id
                )
            elif event_type == "clear_chat":
                receiver_id = data.get("receiver")
                await manager.broadcast_to_peers(
                    {"type": "clear_chat", "sender": user_id},
                    user_id,
                    receiver_id
                )
    except WebSocketDisconnect:
        manager.disconnect(user_id)

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
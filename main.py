import json
import os
import io
from datetime import datetime
from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Request, Body, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from .storage import Storage
from .auth import hash_password, verify_password, create_access_token, decode_access_token
from .face_engine import FaceEngine

app = FastAPI()
storage = Storage()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")


# List all unknown face images
@app.get("/api/unknown-faces")
def list_unknown_faces(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    folder = os.path.join(os.path.dirname(__file__), "unknown_faces")
    if not os.path.exists(folder):
        return []
    return sorted([f for f in os.listdir(folder) if f.lower().endswith('.jpg')])

# Serve an unknown face image
@app.get("/api/unknown-faces/{filename}")
def get_unknown_face(filename: str, token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    folder = os.path.join(os.path.dirname(__file__), "unknown_faces")
    file_path = os.path.join(folder, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    from .crypto_module import AESCipher
    KEY_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "aes.key"))
    with open(KEY_PATH, "rb") as f:
        _aes_key = f.read()
    aes_cipher = AESCipher(_aes_key)
    with open(file_path, "rb") as f:
        encrypted = f.read()
    try:
        decrypted = aes_cipher.decrypt(encrypted)
    except Exception:
        raise HTTPException(status_code=500, detail="Image decryption failed")
    from fastapi.responses import StreamingResponse
    return StreamingResponse(io.BytesIO(decrypted), media_type="image/jpeg", headers={
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Credentials": "true"
    })

# Delete an unknown face image
@app.delete("/api/unknown-faces/{filename}")
def delete_unknown_face(filename: str, token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    folder = os.path.join(os.path.dirname(__file__), "unknown_faces")
    file_path = os.path.join(folder, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    os.remove(file_path)
    return {"status": "deleted"}



# Root endpoint for health check and landing
@app.get("/")
def read_root():
    return {"message": "Palantir backend is running"}

# Serve favicon.ico if present in project root
@app.get("/favicon.ico")
def favicon():
    favicon_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "favicon.ico")
    if os.path.exists(favicon_path):
        return FileResponse(favicon_path)
    return FileResponse(os.path.join(os.path.dirname(__file__), "..", "frontend", "favicon.ico"), media_type="image/x-icon")

origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = Storage()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")

# User registration endpoint (for initial setup)
@app.post("/api/register")
def register(username: str = Body(...), password: str = Body(...)):
    if storage.get_user(username):
        raise HTTPException(status_code=400, detail="User already exists")
    hashed = hash_password(password)
    storage.add_user(username, hashed)
    return {"status": "registered"}

# Login endpoint
@app.post("/api/login")
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = storage.get_user(form_data.username)
    if not user or not verify_password(form_data.password, user[2]):
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    access_token = create_access_token({"sub": user[1]})
    return {"access_token": access_token, "token_type": "bearer"}

# Register a new face
@app.post("/api/faces/register")
def register_face(name: str = Form(...), file: UploadFile = File(...), token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    image_bytes = file.file.read()
    encoding = FaceEngine.encode_face(image_bytes)
    if encoding is None:
        raise HTTPException(status_code=400, detail="No face detected")
    storage.add_face(name, encoding.tobytes())
    return {"status": "success"}

# Recognize face from live webcam frame
@app.post("/api/faces/recognize")
async def recognize_face(file: UploadFile = File(...), token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    image_bytes = await file.read()
    import os
    from datetime import datetime
    from PIL import Image
    import io

    encoding = FaceEngine.encode_face(image_bytes)
    timestamp = datetime.now().isoformat()
    if encoding is None:
        storage.add_log(timestamp, "No face detected")
        return JSONResponse({"result": "No face detected"}, status_code=200)
    faces = storage.get_faces()
    if not faces:
        # Save unknown face image (encrypted)
        try:
            img = Image.open(io.BytesIO(image_bytes))
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            from .crypto_module import AESCipher
            KEY_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "aes.key"))
            with open(KEY_PATH, "rb") as f:
                _aes_key = f.read()
            aes_cipher = AESCipher(_aes_key)
            encrypted = aes_cipher.encrypt(buf.getvalue())
            save_path = os.path.join(os.path.dirname(__file__), "unknown_faces", f"unknown_{timestamp.replace(':','-')}.jpg")
            with open(save_path, "wb") as f:
                f.write(encrypted)
        except Exception:
            pass
        storage.add_log(timestamp, "Unknown face detected")
        return JSONResponse({"result": "Unknown"}, status_code=200)
    known_encodings = [f[2] for f in faces]
    names = [f[1] for f in faces]
    matches = FaceEngine.compare_faces(known_encodings, encoding)
    for idx, match in enumerate(matches):
        if match:
            storage.add_log(timestamp, f"Recognized: {names[idx]}")
            return {"result": names[idx]}
    # Save unknown face image (encrypted)
    try:
        img = Image.open(io.BytesIO(image_bytes))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        from .crypto_module import AESCipher
        KEY_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "aes.key"))
        with open(KEY_PATH, "rb") as f:
            _aes_key = f.read()
        aes_cipher = AESCipher(_aes_key)
        encrypted = aes_cipher.encrypt(buf.getvalue())
        save_path = os.path.join(os.path.dirname(__file__), "unknown_faces", f"unknown_{timestamp.replace(':','-')}.jpg")
        with open(save_path, "wb") as f:
            f.write(encrypted)
    except Exception:
        pass
    storage.add_log(timestamp, "Unknown face detected")
    return {"result": "Unknown"}

# List all known faces
@app.get("/api/faces/list")
def list_faces(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    faces = storage.get_faces()
    return [{"id": f[0], "name": f[1]} for f in faces]

# Delete a face by id
@app.delete("/api/faces/{face_id}")
def delete_face(face_id: int, token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    storage.delete_face(face_id)
    return {"status": "deleted"}

# Get encrypted recognition logs
@app.get("/api/logs/summary")
def get_logs(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    logs = storage.get_logs()
    return [{"timestamp": ts, "event": ev} for ts, ev in logs]

# Export all user data (faces and logs)
@app.get("/api/privacy/export")
def export_data(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    faces = storage.get_faces()
    logs = storage.get_logs()
    data = {"faces": [{"id": f[0], "name": f[1]} for f in faces], "logs": logs}
    return data

# Delete all user data (faces and logs)
@app.delete("/api/privacy/delete")
def delete_data(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    storage.delete_all()
    # Also delete all unknown face images
    folder = os.path.abspath(os.path.join(os.path.dirname(__file__), "unknown_faces"))
    if os.path.exists(folder):
        for f in os.listdir(folder):
            if f.lower().endswith('.jpg'):
                try:
                    os.remove(os.path.join(folder, f))
                except Exception:
                    pass
    return {"status": "all data deleted"}

# Root endpoint for health check and landing
@app.get("/")
def read_root():
    return {"message": "Palantir backend is running"}

# Serve favicon.ico if present in project root
@app.get("/favicon.ico")
def favicon():
    favicon_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "favicon.ico")
    if os.path.exists(favicon_path):
        return FileResponse(favicon_path)
    return FileResponse(os.path.join(os.path.dirname(__file__), "..", "frontend", "favicon.ico"), media_type="image/x-icon")

origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage = Storage()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")

@app.post("/api/login")
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = storage.get_user(form_data.username)
    if not user or not verify_password(form_data.password, user[2]):
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    access_token = create_access_token({"sub": user[1]})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/api/faces/register")
def register_face(name: str, file: UploadFile = File(...), token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    image_bytes = file.file.read()
    encoding = FaceEngine.encode_face(image_bytes)
    if encoding is None:
        raise HTTPException(status_code=400, detail="No face detected")
    storage.add_face(name, encoding.tobytes())
    return {"status": "success"}

@app.get("/api/faces/recognize")
def recognize_face(file: UploadFile = File(...), token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    image_bytes = file.file.read()
    encoding = FaceEngine.encode_face(image_bytes)
    if encoding is None:
        return {"recognized": False}
    faces = storage.get_faces()
    known_encodings = [f[2] for f in faces]
    results = FaceEngine.compare_faces(known_encodings, encoding)
    recognized = any(results)
    if recognized:
        storage.add_log(datetime.now().isoformat(), "Face recognized")
    return {"recognized": recognized}

@app.get("/api/logs/summary")
def get_logs(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    logs = storage.get_logs()
    return {"logs": logs}

@app.delete("/api/faces/{face_id}")
def delete_face(face_id: int, token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    storage.delete_face(face_id)
    return {"status": "deleted"}

@app.delete("/api/privacy/delete_all")
def delete_all(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    storage.delete_all()
    return {"status": "all data deleted"}

@app.get("/api/privacy/export")
def export_data(token: str = Depends(oauth2_scheme)):
    try:
        decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")
    # Export faces and logs
    faces = storage.get_faces()
    logs = storage.get_logs()
    return {"faces": faces, "logs": logs}

# Public endpoint to serve unknown face images for frontend thumbnails (no auth)
@app.get("/public/unknown-faces/{filename}")
def public_get_unknown_face(filename: str):
    # Always resolve path relative to this file's directory
    folder = os.path.abspath(os.path.join(os.path.dirname(__file__), "unknown_faces"))
    file_path = os.path.join(folder, filename)
    if not os.path.exists(file_path):
        print(f"[DEBUG] File not found: {file_path}")
        raise HTTPException(status_code=404, detail="File not found")
    from .crypto_module import AESCipher
    KEY_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "aes.key"))
    with open(KEY_PATH, "rb") as f:
        _aes_key = f.read()
    aes_cipher = AESCipher(_aes_key)
    with open(file_path, "rb") as f:
        encrypted = f.read()
    try:
        decrypted = aes_cipher.decrypt(encrypted)
    except Exception:
        raise HTTPException(status_code=500, detail="Image decryption failed")
    from fastapi.responses import StreamingResponse
    return StreamingResponse(io.BytesIO(decrypted), media_type="image/jpeg", headers={
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Credentials": "true"
    })

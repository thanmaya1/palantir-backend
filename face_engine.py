import face_recognition
import io

class FaceEngine:
    @staticmethod
    def encode_face(image_bytes: bytes):
        img = face_recognition.load_image_file(io.BytesIO(image_bytes))
        encodings = face_recognition.face_encodings(img)
        if encodings:
            return encodings[0]
        return None

    @staticmethod
    def compare_faces(known_encodings, face_encoding, tolerance=0.6):
        return face_recognition.compare_faces(known_encodings, face_encoding, tolerance)

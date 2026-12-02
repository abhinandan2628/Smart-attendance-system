"""
face_service.py - OpenCV YuNet + SFace face detection and local face recognition.

Why this approach fits a 1st-year mini-project:
- Uses built-in `opencv-python-headless` (`FaceDetectorYN` + `FaceRecognizerSF`)
  with official lightweight ONNX weights stored locally in `backend/cv_models/`
  — no heavy `dlib` or C++ compiler setup required.
- `FaceDetectorYN` detects faces and 5 facial landmarks (eyes, nose, mouth),
  and `FaceRecognizerSF.alignCrop()` aligns the face across distance, tilt,
  lighting, and left/right angles before computing a 128-dim identity vector.
- Includes an explicit, clearly labeled Demo Simulation Mode toggle for laptops
  without a working webcam.
"""

import base64
import binascii
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

# Maximum decoded frame size allowed (8 MB) to guard against oversized payloads
MAX_IMAGE_BYTES = 8 * 1024 * 1024

MODELS_DIR = Path(__file__).resolve().parent / "cv_models"
YUNET_MODEL_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL_PATH = MODELS_DIR / "face_recognition_sface_2021dec.onnx"

PRIVACY_NOTICE = (
    "Student facial data is stored strictly as mathematical 128-dimensional "
    "feature vectors (never raw photos on disk for attendance). Enrollment "
    "requires explicit student consent, face matching is restricted to the active "
    "class and section roster, and all biometric records can be permanently "
    "deleted in one click."
)


class FaceServiceConfig:
    """Runtime settings initialized from .env + persisted JSON and editable on Settings."""

    def __init__(self) -> None:
        self.settings_path = Path(
            os.getenv(
                "SETTINGS_STATE_PATH",
                str(Path(__file__).resolve().parent / ".settings_state.json"),
            )
        )
        raw_mode = os.getenv("FACE_RECOGNITION_MODE", "opencv").strip().lower()
        self.face_recognition_mode: str = (
            raw_mode if raw_mode in ("opencv", "demo") else "opencv"
        )
        # Official OpenCV SFace cosine threshold is 0.363; 0.52 provides strong
        # high-confidence matches while 0.36-0.52 flags borderline cases for review.
        self.match_threshold: float = float(os.getenv("MATCH_THRESHOLD", "0.52"))
        self.review_threshold: float = float(os.getenv("REVIEW_THRESHOLD", "0.36"))
        self.min_gap_threshold: float = float(os.getenv("MIN_GAP_THRESHOLD", "0.06"))
        self.load()

    def load(self) -> None:
        """Load saved settings from disk if present."""
        if not self.settings_path.exists():
            return
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except Exception:
            return
        mode = str(data.get("face_recognition_mode", "")).lower()
        if mode in ("opencv", "demo"):
            self.face_recognition_mode = mode
        if "match_threshold" in data:
            self.match_threshold = float(data["match_threshold"])
        if "review_threshold" in data:
            self.review_threshold = float(data["review_threshold"])
        if "min_gap_threshold" in data:
            self.min_gap_threshold = float(data["min_gap_threshold"])

    def save(self) -> None:
        """Persist settings cleanly to disk so preferences survive server restarts."""
        payload = {
            "face_recognition_mode": self.face_recognition_mode,
            "match_threshold": self.match_threshold,
            "review_threshold": self.review_threshold,
            "min_gap_threshold": self.min_gap_threshold,
        }
        self.settings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


config = FaceServiceConfig()

_cv_lock = threading.Lock()

# Initialize OpenCV YuNet detector & SFace recognizer when ONNX weights exist
_yunet_detector: Optional[Any] = None
_sface_recognizer: Optional[Any] = None
if YUNET_MODEL_PATH.exists() and SFACE_MODEL_PATH.exists():
    _yunet_detector = cv2.FaceDetectorYN.create(
        str(YUNET_MODEL_PATH),
        "",
        (320, 320),
        score_threshold=0.60,
        nms_threshold=0.30,
        top_k=5000,
    )
    _sface_recognizer = cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")

# Fallback Haar Cascade (used only if ONNX files are absent)
_DEFAULT_CASCADE_PATH = os.path.join(
    cv2.data.haarcascades, "haarcascade_frontalface_default.xml"
)
_primary_cascade = cv2.CascadeClassifier(_DEFAULT_CASCADE_PATH)


def is_opencv_ready() -> bool:
    """Return True when OpenCV YuNet + SFace (or Haar fallback) are ready."""
    return (_yunet_detector is not None and _sface_recognizer is not None) or (
        not _primary_cascade.empty()
    )


def decode_base64_image(image_base64: str) -> np.ndarray:
    """
    Decode a base64 or Data URL JPEG/PNG string into an OpenCV BGR image.
    Raises ValueError with a clear student-friendly message on corrupted frames.
    """
    if not image_base64 or not isinstance(image_base64, str):
        raise ValueError("Empty image frame received.")

    payload = image_base64.strip()
    if "," in payload and payload.lower().startswith("data:image"):
        payload = payload.split(",", 1)[1]

    if not payload:
        raise ValueError("Corrupted image frame: missing base64 image data.")

    try:
        raw_bytes = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Corrupted image frame: invalid base64 encoding.") from exc

    if len(raw_bytes) < 100:
        raise ValueError("Corrupted image frame: image data is too small or incomplete.")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image frame exceeds the 8 MB size limit.")

    np_buffer = np.frombuffer(raw_bytes, dtype=np.uint8)
    image = cv2.imdecode(np_buffer, cv2.IMREAD_COLOR)
    if image is None or image.size == 0 or image.ndim != 3:
        raise ValueError("Corrupted image frame: unable to decode JPEG/PNG bytes.")

    height, width = image.shape[:2]
    if height < 48 or width < 48:
        raise ValueError(
            "Image resolution is too small for face detection (minimum 48x48)."
        )

    return image


def detect_faces_with_landmarks(
    image: np.ndarray,
) -> List[Tuple[List[int], Optional[np.ndarray]]]:
    """
    Detect faces using OpenCV YuNet (returns bounding box + 5-landmark detection row
    needed for SFace alignment). Sorted left-to-right.
    """
    if _yunet_detector is not None and _sface_recognizer is not None:
        img_h, img_w = image.shape[:2]
        with _cv_lock:
            _yunet_detector.setInputSize((img_w, img_h))
            _, raw_faces = _yunet_detector.detect(image)

        if raw_faces is None or len(raw_faces) == 0:
            return []

        results: List[Tuple[List[int], Optional[np.ndarray]]] = []
        for row in raw_faces:
            x, y, w, h = [int(round(v)) for v in row[:4]]
            if w < 24 or h < 24:
                continue
            results.append(([max(0, x), max(0, y), w, h], row))

        results.sort(key=lambda item: item[0][0])
        return results

    # Fallback if ONNX files are missing
    if _primary_cascade.empty():
        raise RuntimeError("OpenCV face detector failed to load.")

    gray = cv2.equalizeHist(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    img_h, img_w = gray.shape
    min_dim = max(40, min(img_h, img_w) // 8)
    boxes = _primary_cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_dim, min_dim)
    )
    if len(boxes) == 0:
        return []
    sorted_boxes = sorted(
        [[int(x), int(y), int(w), int(h)] for (x, y, w, h) in boxes],
        key=lambda b: b[0],
    )
    return [(bbox, None) for bbox in sorted_boxes]


def detect_faces(image: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Convenience wrapper returning just (x, y, w, h) bounding boxes."""
    return [tuple(bbox) for bbox, _ in detect_faces_with_landmarks(image)]  # type: ignore[misc]


def extract_face_embedding(
    image: np.ndarray,
    face_row: Optional[np.ndarray],
    bbox: List[int],
    check_blur: bool = False,
) -> List[float]:
    """
    Align the detected face using its 5 landmarks (eyes, nose, mouth) and extract
    a normalized 128-dimensional SFace identity vector.
    """
    x, y, w, h = bbox
    img_h, img_w = image.shape[:2]
    x1, y1 = max(0, x), max(0, y)
    x2, y2 = min(img_w, x + w), min(img_h, y + h)

    if check_blur and x2 > x1 and y2 > y1:
        roi_gray = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(roi_gray, cv2.CV_64F).var())
        if sharpness < 4.0:
            raise ValueError(
                "Captured face frame is too blurry or blank. Hold still in clear lighting."
            )

    if _sface_recognizer is None or face_row is None:
        raise RuntimeError(
            "OpenCV SFace recognition model files are missing in backend/cv_models/."
        )

    with _cv_lock:
        aligned_face = _sface_recognizer.alignCrop(image, face_row)
        feature = _sface_recognizer.feature(aligned_face)

    vec = feature.astype(np.float32).flatten()
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec = vec / norm

    return [round(float(v), 6) for v in vec]


def build_enrollment_embedding(
    frames: List[str],
    pose_labels: Optional[List[str]] = None,
) -> Tuple[bytes, int]:
    """
    Validate 3-5 enrollment frames (each must contain exactly 1 clear face),
    extract aligned 128-d SFace embeddings, and serialize them for SQLite.
    """
    if len(frames) < 3 or len(frames) > 5:
        raise ValueError("Please capture between 3 and 5 live frames for enrollment.")

    if pose_labels and len(pose_labels) == len(frames):
        clean_labels = [
            str(lbl).strip() or f"Frame {i}"
            for i, lbl in enumerate(pose_labels, start=1)
        ]
    else:
        clean_labels = [f"Frame {i}" for i in range(1, len(frames) + 1)]

    vectors: List[List[float]] = []
    for label, frame_b64 in zip(clean_labels, frames):
        try:
            image = decode_base64_image(frame_b64)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc

        detections = detect_faces_with_landmarks(image)
        if len(detections) == 0:
            raise ValueError(
                f"{label}: No clear face detected. Turn slightly less sharply and ensure good front lighting."
            )
        if len(detections) > 1:
            raise ValueError(
                f"{label}: Multiple faces detected ({len(detections)}). "
                "Only one student should appear during enrollment."
            )

        bbox, face_row = detections[0]
        try:
            vector = extract_face_embedding(image, face_row, bbox, check_blur=True)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        vectors.append(vector)

    matrix = np.array(vectors, dtype=np.float32)
    mean_vec = np.mean(matrix, axis=0)
    mean_norm = float(np.linalg.norm(mean_vec))
    if mean_norm > 1e-8:
        mean_vec = mean_vec / mean_norm

    payload = {
        "model": "opencv-sface-v1",
        "pose_labels": clean_labels,
        "vectors": vectors,
        "mean": [round(float(v), 6) for v in mean_vec],
    }
    return json.dumps(payload).encode("utf-8"), len(vectors)


def _cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute cosine similarity between two normalized SFace vectors, clamped to [0, 1]."""
    if vec_a.shape != vec_b.shape:
        return 0.0
    score = float(np.dot(vec_a, vec_b))
    return max(0.0, min(1.0, score))


def match_face_against_roster(
    probe_embedding: List[float],
    enrolled_roster: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Compare a single detected face embedding ONLY against the enrolled students
    in the active session's class and section.
    Returns match_status ('Matched', 'Needs Review', or 'Unrecognized'),
    best matching student info, and confidence score.
    """
    if not enrolled_roster:
        return {
            "match_status": "Unrecognized",
            "student": None,
            "confidence_score": 0.0,
            "reason": "No enrolled students found in this class and section.",
        }

    probe = np.array(probe_embedding, dtype=np.float32)
    scored_candidates: List[Tuple[float, Dict[str, Any]]] = []
    legacy_students: List[Dict[str, Any]] = []

    for entry in enrolled_roster:
        try:
            stored = json.loads(entry["embedding_blob"].decode("utf-8"))
        except Exception:
            continue

        if stored.get("model") != "opencv-sface-v1":
            legacy_students.append(entry)
            continue

        sample_vectors = [np.array(v, dtype=np.float32) for v in stored.get("vectors", [])]
        mean_vec = np.array(stored.get("mean", []), dtype=np.float32)
        if not sample_vectors and mean_vec.size == 0:
            continue

        sample_scores = [_cosine_similarity(probe, sv) for sv in sample_vectors]
        max_sample = max(sample_scores) if sample_scores else 0.0
        mean_score = (
            _cosine_similarity(probe, mean_vec) if mean_vec.size > 0 else max_sample
        )

        # Favor the closest enrolled pose (Front, Left Side, or Right Side)
        combined_score = 0.75 * max_sample + 0.25 * mean_score
        scored_candidates.append((combined_score, entry))

    if not scored_candidates:
        if legacy_students:
            return {
                "match_status": "Needs Review",
                "student": legacy_students[0] if len(legacy_students) == 1 else None,
                "confidence_score": 0.0,
                "reason": (
                    "Enrolled face template uses the previous model format. "
                    "Please re-enroll once under Students -> Manage Face to activate SFace recognition."
                ),
            }
        return {
            "match_status": "Unrecognized",
            "student": None,
            "confidence_score": 0.0,
            "reason": "No valid facial embeddings available in this roster.",
        }

    scored_candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_student = scored_candidates[0]
    second_score = scored_candidates[1][0] if len(scored_candidates) > 1 else 0.0
    gap = best_score - second_score

    best_score_rounded = round(float(best_score), 4)

    if best_score >= config.match_threshold and (
        len(scored_candidates) == 1 or gap >= config.min_gap_threshold
    ):
        return {
            "match_status": "Matched",
            "student": best_student,
            "confidence_score": best_score_rounded,
            "reason": f"High-confidence SFace match within class roster ({best_score_rounded:.0%}).",
        }

    if best_score >= config.review_threshold:
        reason = (
            f"Ambiguous similarity gap ({gap:.2f}) between top roster candidates — verify manually."
            if len(scored_candidates) > 1 and gap < config.min_gap_threshold
            else f"Moderate confidence ({best_score_rounded:.0%}) — teacher review required."
        )
        return {
            "match_status": "Needs Review",
            "student": best_student,
            "confidence_score": best_score_rounded,
            "reason": reason,
        }

    legacy_note = ""
    if legacy_students:
        names = ", ".join(s["full_name"] for s in legacy_students)
        legacy_note = f" (Note: {names} must re-enroll once under Manage Face to upgrade to SFace.)"

    return {
        "match_status": "Unrecognized",
        "student": None,
        "confidence_score": best_score_rounded,
        "reason": f"Confidence ({best_score_rounded:.0%}) is below review threshold. Not matched to roster.{legacy_note}",
    }

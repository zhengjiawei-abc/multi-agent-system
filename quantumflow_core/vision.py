from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any


class VisionUnavailable(RuntimeError):
    pass


class VisionEngine:
    """Optional OpenCV + YOLO image analysis.

    OpenCV powers image inspection and annotation. Ultralytics is imported
    lazily so the rest of QuantumFlow remains usable when the vision extra is
    not installed.
    """

    def __init__(self, workspace_root: str | Path):
        self.workspace_root = Path(workspace_root).resolve()

    def capabilities(self) -> dict[str, Any]:
        cv2_available = importlib.util.find_spec("cv2") is not None
        yolo_available = importlib.util.find_spec("ultralytics") is not None
        rapidocr_available = importlib.util.find_spec("rapidocr_onnxruntime") is not None
        paddleocr_available = importlib.util.find_spec("paddleocr") is not None
        return {
            "opencv": {
                "available": cv2_available,
                "version": self._module_version("cv2"),
            },
            "yolo": {
                "available": yolo_available,
                "version": self._module_version("ultralytics"),
                "model_env": os.getenv("QF_YOLO_MODEL", ""),
            },
            "ocr": {
                "available": rapidocr_available or paddleocr_available,
                "backends": {
                    "rapidocr": rapidocr_available,
                    "paddleocr": paddleocr_available,
                },
            },
            "install_hint": (
                "pip install -r requirements-vision.txt for OpenCV/OCR; "
                "pip install -r requirements-yolo.txt for YOLO."
            ),
        }

    def inspect_image(self, image_path: str | Path) -> dict[str, Any]:
        path = Path(image_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(str(path))
        if importlib.util.find_spec("cv2") is None:
            raise VisionUnavailable("OpenCV is not installed. Run pip install -r requirements-vision.txt.")

        import cv2  # type: ignore
        import numpy as np  # type: ignore

        try:
            image = np.fromfile(str(path), dtype=np.uint8)
            image = cv2.imdecode(image, cv2.IMREAD_UNCHANGED)
        except Exception:
            image = None
        if image is None:
            raise ValueError(f"OpenCV could not decode image: {path}")
        height, width = image.shape[:2]
        channels = 1 if len(image.shape) == 2 else int(image.shape[2])
        sample = image.reshape(-1, channels)
        means = sample.mean(axis=0).tolist()
        return {
            "ok": True,
            "backend": "opencv",
            "path": str(path),
            "width": int(width),
            "height": int(height),
            "channels": channels,
            "mean_bgr": [round(float(value), 3) for value in means],
            "bytes": path.stat().st_size,
            "numpy": getattr(np, "__version__", None),
        }

    def detect_image(
        self,
        image_path: str | Path,
        model_path: str | Path | None = None,
        confidence: float = 0.25,
        save_annotated: bool = True,
    ) -> dict[str, Any]:
        path = Path(image_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(str(path))
        if importlib.util.find_spec("ultralytics") is None:
            raise VisionUnavailable("Ultralytics YOLO is not installed. Run pip install -r requirements-vision.txt.")
        if importlib.util.find_spec("cv2") is None:
            raise VisionUnavailable("OpenCV is required for YOLO annotation.")

        from ultralytics import YOLO  # type: ignore
        import cv2  # type: ignore

        model_ref = str(model_path or os.getenv("QF_YOLO_MODEL", "")).strip()
        if not model_ref:
            raise VisionUnavailable(
                "No YOLO model configured. Pass model_path or set QF_YOLO_MODEL to a local .pt/.onnx file."
            )
        candidate = Path(model_ref)
        if not candidate.is_absolute():
            candidate = self.workspace_root / candidate
        if candidate.suffix and not candidate.exists():
            raise FileNotFoundError(f"YOLO model not found: {candidate}")

        model = YOLO(str(candidate) if candidate.exists() else model_ref)
        results = model.predict(
            source=str(path),
            conf=max(0.01, min(float(confidence), 0.99)),
            save=False,
            verbose=False,
        )
        detections: list[dict[str, Any]] = []
        names = getattr(model, "names", {}) or {}
        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            for box in boxes:
                class_id = int(box.cls[0].item())
                xyxy = [round(float(value), 2) for value in box.xyxy[0].tolist()]
                detections.append(
                    {
                        "class_id": class_id,
                        "class_name": str(names.get(class_id, class_id)),
                        "confidence": round(float(box.conf[0].item()), 4),
                        "xyxy": xyxy,
                    }
                )

        response: dict[str, Any] = {
            "ok": True,
            "backend": "ultralytics",
            "image": str(path),
            "model": str(candidate) if candidate.exists() else model_ref,
            "confidence": confidence,
            "count": len(detections),
            "detections": detections,
        }
        if save_annotated and results:
            annotated = results[0].plot()
            output_dir = self.workspace_root / "artifacts" / "vision"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"{path.stem}-detected{path.suffix or '.jpg'}"
            suffix = output_path.suffix or ".jpg"
            encoded_ok, encoded = cv2.imencode(suffix, annotated)
            if not encoded_ok:
                raise RuntimeError(f"Failed to write annotated image: {output_path}")
            output_path.write_bytes(encoded.tobytes())
            response["annotated_path"] = str(output_path)
        return response

    def ocr_image(
        self,
        image_path: str | Path,
        min_confidence: float = 0.5,
        language: str = "auto",
    ) -> dict[str, Any]:
        path = Path(image_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(str(path))
        threshold = max(0.0, min(float(min_confidence), 1.0))
        if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
            return self._ocr_with_rapidocr(path, threshold, language)
        if importlib.util.find_spec("paddleocr") is not None:
            return self._ocr_with_paddleocr(path, threshold, language)
        raise VisionUnavailable(
            "No OCR backend installed. Run pip install -r requirements-vision.txt."
        )

    def _ocr_with_rapidocr(
        self,
        path: Path,
        threshold: float,
        language: str,
    ) -> dict[str, Any]:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        engine = RapidOCR()
        raw_result, elapsed = engine(str(path))
        lines: list[dict[str, Any]] = []
        for item in raw_result or []:
            if not isinstance(item, (list, tuple)) or len(item) < 3:
                continue
            box, text, score = item[0], str(item[1]), float(item[2])
            if score < threshold or not text.strip():
                continue
            points = [[float(point[0]), float(point[1])] for point in box]
            y_center = sum(point[1] for point in points) / max(1, len(points))
            x_center = sum(point[0] for point in points) / max(1, len(points))
            lines.append(
                {
                    "text": text.strip(),
                    "confidence": round(score, 4),
                    "box": points,
                    "x": round(x_center, 2),
                    "y": round(y_center, 2),
                }
            )
        lines.sort(key=lambda item: (round(item["y"] / 12), item["x"]))
        return {
            "ok": True,
            "backend": "rapidocr-onnxruntime",
            "image": str(path),
            "language": language,
            "min_confidence": threshold,
            "count": len(lines),
            "text": "\n".join(line["text"] for line in lines),
            "lines": lines[:500],
            "elapsed": elapsed,
        }

    def _ocr_with_paddleocr(
        self,
        path: Path,
        threshold: float,
        language: str,
    ) -> dict[str, Any]:
        from paddleocr import PaddleOCR  # type: ignore

        engine = PaddleOCR(use_angle_cls=True, lang=language if language != "auto" else "ch")
        raw_result = engine.ocr(str(path), cls=True)
        lines: list[dict[str, Any]] = []
        for page in raw_result or []:
            for item in page or []:
                if not isinstance(item, (list, tuple)) or len(item) < 2:
                    continue
                box, text_score = item[0], item[1]
                if not isinstance(text_score, (list, tuple)) or len(text_score) < 2:
                    continue
                text, score = str(text_score[0]), float(text_score[1])
                if score < threshold or not text.strip():
                    continue
                points = [[float(point[0]), float(point[1])] for point in box]
                y_center = sum(point[1] for point in points) / max(1, len(points))
                x_center = sum(point[0] for point in points) / max(1, len(points))
                lines.append(
                    {
                        "text": text.strip(),
                        "confidence": round(score, 4),
                        "box": points,
                        "x": round(x_center, 2),
                        "y": round(y_center, 2),
                    }
                )
        lines.sort(key=lambda item: (round(item["y"] / 12), item["x"]))
        return {
            "ok": True,
            "backend": "paddleocr",
            "image": str(path),
            "language": language,
            "min_confidence": threshold,
            "count": len(lines),
            "text": "\n".join(line["text"] for line in lines),
            "lines": lines[:500],
            "elapsed": None,
        }

    @staticmethod
    def _module_version(module_name: str) -> str | None:
        try:
            module = __import__(module_name)
            return getattr(module, "__version__", None)
        except Exception:
            return None

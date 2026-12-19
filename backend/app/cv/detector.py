from .camera_sim import opencv, oriented_cell, require_camera


HSV_RANGES = {
    "pallet": ((5, 115, 110), (25, 255, 255)),
    "person": ((136, 95, 100), (171, 255, 255)),
    "vehicle": ((42, 90, 90), (87, 255, 255)),
}


def detect_obstacles(frame, camera_id: str, *, width: int = 40, height: int = 25) -> dict:
    """Detect obstacles using OpenCV color segmentation and calibrated contours."""
    require_camera(camera_id)
    cv2 = opencv()
    import numpy as np

    frame_height, frame_width = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    locations = set()
    detections = []
    for kind, (lower, upper) in HSV_RANGES.items():
        mask = cv2.inRange(hsv, np.array(lower, dtype=np.uint8), np.array(upper, dtype=np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 30:
                continue
            x, y, box_width, box_height = cv2.boundingRect(contour)
            confidence = min(0.99, 0.55 + 0.45 * area / (box_width * box_height))
            if confidence < 0.7:
                continue
            min_x, max_x = x * width // frame_width, (x + box_width - 1) * width // frame_width
            min_y = height - 1 - (y + box_height - 1) * height // frame_height
            max_y = height - 1 - y * height // frame_height
            cells = sorted(oriented_cell(camera_id, cell_x, cell_y, width, height)
                           for cell_x in range(min_x, max_x + 1) for cell_y in range(min_y, max_y + 1))
            locations.update(cells)
            detections.append({
                "camera_id": camera_id,
                "zone_name": None,
                "obstacle_type": kind,
                "bbox": [x / frame_width, y / frame_height, box_width / frame_width, box_height / frame_height],
                "confidence": round(confidence, 3),
                "blocked_cells": [list(cell) for cell in cells],
            })
    detections.sort(key=lambda item: (item["blocked_cells"], item["obstacle_type"]))
    return {"detections": detections, "blocked_cells": [list(cell) for cell in sorted(locations)]}

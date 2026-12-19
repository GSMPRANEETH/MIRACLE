from collections.abc import Callable, Iterable, Iterator
from time import sleep


CAMERA_IDS = ("cam-1", "cam-2", "cam-3")
ORIENTATION = {"cam-1": (False, False), "cam-2": (True, True), "cam-3": (True, False)}
COLORS = {"pallet": (38, 105, 230), "person": (181, 55, 191), "vehicle": (61, 173, 63)}
CELL_PX = 16


def opencv():
    try:
        import cv2
    except ImportError as error:
        raise RuntimeError("Install opencv-python-headless to use simulated cameras.") from error
    return cv2


def require_camera(camera_id: str) -> None:
    if camera_id not in ORIENTATION:
        raise ValueError(f"Unknown camera {camera_id}.")


def oriented_cell(camera_id: str, x: int, y: int, width: int, height: int) -> tuple[int, int]:
    flip_x, flip_y = ORIENTATION[camera_id]
    return width - 1 - x if flip_x else x, height - 1 - y if flip_y else y


def capture(
    camera_id: str,
    obstacle_cells: Iterable[tuple[int, int]],
    *,
    width: int = 40,
    height: int = 25,
    kind: str = "pallet",
):
    """Render a synthetic top-down camera view in a calibrated warehouse grid."""
    require_camera(camera_id)
    if kind not in COLORS:
        raise ValueError(f"Unknown simulated obstacle type {kind}.")
    cv2 = opencv()
    import numpy as np

    frame = np.full((height * CELL_PX, width * CELL_PX, 3), (38, 42, 46), dtype=np.uint8)
    for x in range(0, frame.shape[1], CELL_PX):
        cv2.line(frame, (x, 0), (x, frame.shape[0]), (66, 69, 72), 1)
    for y in range(0, frame.shape[0], CELL_PX):
        cv2.line(frame, (0, y), (frame.shape[1], y), (66, 69, 72), 1)

    cv2.putText(frame, f"{camera_id.upper()}  SIMULATED FEED", (9, 21), cv2.FONT_HERSHEY_SIMPLEX,
                0.47, (200, 208, 211), 1, cv2.LINE_AA)
    for cell_x, cell_y in obstacle_cells:
        if 0 <= cell_x < width and 0 <= cell_y < height:
            cell_x, cell_y = oriented_cell(camera_id, cell_x, cell_y, width, height)
            x = cell_x * CELL_PX
            y = (height - 1 - cell_y) * CELL_PX
            cv2.rectangle(frame, (x + 3, y + 3), (x + CELL_PX - 3, y + CELL_PX - 3), COLORS[kind], -1)
    return frame


def mjpeg_stream(
    camera_id: str,
    obstacle_cells: Callable[[], Iterable[tuple[int, int]]],
    *,
    width: int = 40,
    height: int = 25,
) -> Iterator[bytes]:
    cv2 = opencv()
    while True:
        frame = capture(camera_id, obstacle_cells(), width=width, height=height)
        success, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not success:
            raise RuntimeError("The simulated camera could not encode its frame.")
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + encoded.tobytes() + b"\r\n"
        sleep(0.25)

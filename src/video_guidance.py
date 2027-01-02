"""Transient capture advice. A change in projection is not a measured 3D pose."""

from time import perf_counter

import cv2 as cv
import numpy as np

import video_metric
from video_scene import detect
from video_source import small


def _projection(cal, part):
    """Compare the perspective gradient of the C01 plane in board coordinates.

    G maps the nominal plane into pixels. Its last row is unchanged (up to
    scale) by post-composing any image pan, zoom or roll. Normalize projective
    depth at the board centre and express the gradient across its short edge.
    This gives a cue for a *different projection*, not an angle or distance.
    """
    if not cal or not cal["valid"] or cal["marker_count"] < 6:
        return None
    hull = np.asarray(cal["hull_px"], "f")
    x, y, w, h = part["bbox"]
    center = (x + w / 2, y + h / 2)
    if cv.pointPolygonTest(hull, center, False) < 0:
        return None
    H = np.asarray(cal["H"], float)
    G = np.linalg.inv(H)
    d = G[2] @ [84.0, 120.0, 1.0]
    # Do not extrapolate an extreme perspective from a small patch of markers.
    span = np.ptp(np.asarray(cal["used_mm"]), axis=0)
    if min(span) < 72 or abs(d) < 1e-8:
        return None
    gradient = 168 * G[2, :2] / d
    if np.linalg.norm(gradient) > 0.65:
        return None
    polygon = np.asarray(part["polygon"], "f")
    projected = cv.perspectiveTransform(polygon[:, None], H)
    probes = np.array([[54, 120], [114, 120], [84, 90], [84, 150]], "f")
    pixels = cv.perspectiveTransform(probes[:, None], G)[:, 0]
    return gradient, pixels, cv.minAreaRect(projected)[0], cv.contourArea(projected)


class CaptureGuide:
    """One preview or recording session. No saved frames, IDs or metric scale."""

    def __init__(self):
        self.reference = None
        self.last = None
        self._reset()

    def _reset(self):
        self.part = None
        self.pending = None
        self.front = self.oblique = False

    def _view(self, projection, part, now):
        gradient, pixels, center, area = projection
        center = np.asarray(center)
        color = np.asarray(part["color"])
        if self.part is not None:
            xy, previous_area, previous_color = self.part
            if (
                np.linalg.norm(xy - center) > 15
                or not 0.65 * previous_area <= area <= 1.55 * previous_area
                or np.linalg.norm(previous_color - color) > 55
            ):
                self._reset()
        if self.part is None:
            self.part = center, area, color
        # Require a sustained stop, not one lucky frame in a fast sweep.
        # Zoom and pan should interrupt the stop without adding a new view.
        if (
            self.pending is None
            or np.linalg.norm(gradient - self.pending[0]) > 0.018
            or np.linalg.norm(pixels - self.pending[1], axis=1).max() > 4
        ):
            self.pending = gradient, pixels, now, 0
        base, probes, start, count = self.pending
        self.pending = base, probes, start, count + 1
        if count + 1 < 3 or now - start < 0.55:
            return (
                "Giữ yên vật và máy một giây, để lộ bảng chuẩn.",
                "Keep the part and camera still for a second. Leave the board visible.",
            )
        strength = np.linalg.norm(base)
        # The gap avoids switching categories due to marker jitter. Far-away
        # oblique views can also be nearly affine, so avoid reporting angles.
        self.front |= strength <= 0.045
        self.oblique |= strength >= 0.135
        if self.front and self.oblique:
            return (
                "Đã thấy phối cảnh thay đổi. Quay cận cảnh chi tiết còn khuất.",
                "Perspective changed. Show any hidden details up close.",
            )
        if self.front:
            return (
                "Giữ vật cố định. Đưa máy sang bên để thấy chiều dày.",
                "Leave the part in place. Move to the side to show its thickness.",
            )
        return (
            "Quay thêm từ trên xuống, giữ máy song song với mặt bảng.",
            "Add an overhead view with the camera parallel to the board.",
        )

    def _advice(self, frame, parts, hints, markers):
        now = perf_counter()
        if self.last is not None and now - self.last > 1.5:
            self._reset()
            self.reference = None
        self.last = now
        grid = hints["grid"]
        if (
            any(p["hand_near"] for p in parts)
            or hints["hand"] > 0.12
            or (not parts and hints["hand"] > 0.02)
        ):
            self._reset()
            return (
                "Tay có thể che chi tiết. Đặt vật xuống và rút tay nếu được.",
                "Fingers may hide a feature. Set the part down and move your hand clear.",
            )
        if not grid and self.reference == "board":
            self._reset()
            self.reference = None
            return (
                "Mất dấu bảng chuẩn. Lùi máy để thấy các mã quanh vật.",
                "Board lost. Step back to show the markers around the part.",
            )
        if any(p["clipped"] for p in parts):
            self._reset()
            return (
                "Lùi máy để thấy đủ hai đầu vật.",
                "Step back until both ends are visible.",
            )
        if not grid and not hints["markers"]:
            ticks = video_metric._ticks({"frame": 0, "image": frame})
            if ticks:
                self._reset()
                self.reference = "ticks"
                h, w = frame.shape[:2]
                markers.extend((np.asarray(ticks["ticks_px"]) / [w, h]).tolist())
                return (
                    "Có hàng vạch. Quay rõ số ở hai đầu thước và mặt cần đo.",
                    "Possible ticks. Show both end labels and the measured face.",
                )
        if not grid and self.reference == "ticks":
            self._reset()
            self.reference = None
            return (
                "Không còn thấy hàng vạch. Đưa thước trở lại cạnh vật.",
                "Ticks lost. Put the ruler back next to the part.",
            )
        if not parts:
            self._reset()
            return (
                "Đặt vật trong khung và để lộ các mốc chuẩn.",
                "Keep the item and reference in view.",
            )
        if len(parts) > 1:
            self._reset()
            return (
                "Có nhiều vùng riêng. Tách các vật ra và quay lần lượt.",
                "Several outlines. Separate the parts and show one at a time.",
            )
        if not grid:
            self._reset()
            return (
                "Chưa thấy bảng chuẩn. Đặt thước sát mặt cần đo.",
                "No board. Place a ruler flush with the measured face.",
            )
        projection = _projection(video_metric.board(frame, {}), parts[0])
        if projection is None:
            self._reset()
            return (
                "Chưa kiểm tra được bảng. Lấy nét và để lộ thêm mã quanh vật.",
                "Board check uncertain. Refocus and show more markers around the part.",
            )
        self.reference = "board"
        return self._view(projection, parts[0], now)

    def guide(self, image, lang="vi"):
        frame = small(image, 640)
        parts, hints = detect(frame, {"preview_boxes": True})
        h, w = frame.shape[:2]
        boxes = [
            (x / w, y / h, (x + u) / w, (y + v) / h)
            for x, y, u, v in (p["bbox"] for p in parts)
        ]
        markers = hints.get("references", [])
        advice = self._advice(frame, parts, hints, markers)
        return advice[lang == "en"], boxes, markers

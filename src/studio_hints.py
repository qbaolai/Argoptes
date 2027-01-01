"""Studio display text only. Keep raw evidence, error strings and codes intact."""

import re

# Keyed by the existing tool messages so new backend diagnostics remain visible.
_WARNINGS = {
    "outside_marks": (
        "Outside the marked span. Extend it and remeasure.",
        "Ngoài đoạn chuẩn. Chọn thêm vạch rồi đo lại.",
    ),
    "off_axis": (
        "Tilted segment. Only its length along the ruler is shown.",
        "Đoạn đo bị xiên. Số đo chỉ là hình chiếu dọc thước.",
    ),
    "outside_plane": (
        "Outside the reference rectangle. Use a larger one.",
        "Ngoài khung chuẩn. Dùng khung lớn hơn.",
    ),
    "far_from_ruler": (
        "Move the ruler closer to the part.",
        "Đặt thước sát chi tiết hơn.",
    ),
    "scale_drift": (
        "Scale varies. Check tick spacing and camera angle.",
        "Tỉ lệ thay đổi. Kiểm tra khoảng vạch và góc chụp.",
    ),
    "only_three_marks": (
        "Only 3 marks. Use 4–5 for a cross-check.",
        "Mới có 3 vạch. Chọn 4–5 vạch để kiểm tra chéo.",
    ),
    "verify_cm": (
        "Check that each interval spans 1 cm.",
        "Đối chiếu số trên thước. Mỗi khoảng phải là 1 cm.",
    ),
    "coplanarity_unknown": (
        "Check that the ruler is flush with the measured face.",
        "Kiểm tra thước có cùng mặt phẳng với bề mặt đo không.",
    ),
    "uncorrected_lens": (
        "Lens distortion uncorrected. Check scale near the edges.",
        "Chưa sửa méo ảnh. Kiểm tra tỉ lệ ở rìa ảnh.",
    ),
    "estimated_plane": (
        "Estimated plane. Check a known perpendicular length.",
        "Mặt phẳng ước tính. Kiểm tra bằng một đoạn vuông góc đã biết độ dài.",
    ),
    "partial_arc": (
        "Partial rim. Check the fit on a clearer view.",
        "Chỉ thấy một phần vành. Kiểm tra lại trên ảnh rõ hơn.",
    ),
    "uniform_scale_only": (
        "One scale assumed. Check perspective.",
        "Đang dùng một tỉ lệ cho cả ảnh. Kiểm tra phối cảnh.",
    ),
    "need_planar_reference": (
        "Pixels only. Mark four corners for mm.",
        "Chỉ có số đo theo pixel. Chọn 4 góc chuẩn để đo bằng mm.",
    ),
}

_ALIASES = {
    "off axis, projection only": "off_axis",
    "outside anchors": "outside_marks",
    "outside anchors, remeasure": "outside_marks",
    "outside frame": "outside_plane",
    "far from ruler": "far_from_ruler",
    "scale varies": "scale_drift",
    "only three marks": "only_three_marks",
}

_QUALITY = {
    "Stabilize camera and refocus": (
        "Hold steady and refocus",
        "Giữ máy chắc và lấy nét lại",
    ),
    "Increase diffuse lighting": ("Add soft light", "Tăng ánh sáng tán xạ"),
    "Reduce glare or change light angle": (
        "Move the light to reduce glare",
        "Đổi góc chiếu sáng để giảm lóa",
    ),
    "Move closer for detail": (
        "Move closer for detail",
        "Đưa máy lại gần để thấy rõ chi tiết",
    ),
    "Check ruler plane and four anchors. Capture side and bottom views.": (
        "Keep the ruler flat beside the part. Use a separate length to check the scale.",
        "Đặt thước sát vật, ngang mặt cần đo. Kiểm tra tỉ lệ bằng một đoạn khác.",
    ),
}

_OPEN = (
    "Open an image or take a snapshot first.",
    "Mở ảnh hoặc chụp một khung hình trước.",
)
_WAIT = (
    "Analysis in progress. Wait for it to finish.",
    "Đang phân tích. Vui lòng đợi đến khi hoàn tất.",
)
_CAMERA = (
    "Check the camera connection, permissions and other apps using it.",
    "Kiểm tra kết nối, quyền truy cập và ứng dụng đang dùng camera.",
)
_REOPEN = (
    "Reopen the original image and choose the matching lens profile.",
    "Mở lại ảnh gốc và chọn đúng hồ sơ ống kính.",
)
_TWO = ("Pick the two endpoints of the segment.", "Chọn hai đầu mút của đoạn cần đo.")
_MARKS = (
    "Include 3 long cm marks or pick 4–5 consecutive marks by hand.",
    "Khoanh ít nhất 3 vạch cm dài hoặc tự chọn 4–5 vạch liên tiếp.",
)
_PLANE = (
    "Mark all 4 corners of a known rectangle in order around its edges.",
    "Chọn lần lượt 4 góc theo chu vi hình chữ nhật đã biết kích thước.",
)
_FLAT = (
    "Retake the photo facing the surface straight on. Keep all 4 corners visible.",
    "Chụp lại vuông góc với bề mặt và giữ đủ 4 góc trong ảnh.",
)
_AXIS = (
    "Measure along the ruler only. Use 4 corners for transverse distances.",
    "Chỉ đo dọc theo thước. Muốn đo ngang, hãy chọn 4 góc chuẩn.",
)
_VIEWS = (
    "Views disagree. Check the same endpoints and scale in each image.",
    "Các ảnh cho kết quả khác nhau. Kiểm tra lại hai đầu mút và tỉ lệ ở từng ảnh.",
)

_MESSAGES = {
    "Cannot start Argoptes": (
        "Open Argoptes manually and retry the connection.",
        "Mở Argoptes trực tiếp rồi thử kết nối lại.",
    ),
    "Analysis in progress. Please wait.": _WAIT,
    "Busy": _WAIT,
    "3D analysis or calibration in progress.": (
        "Wait for the current 3D analysis or calibration.",
        "Đợi phân tích 3D hoặc hiệu chuẩn hoàn tất.",
    ),
    "Analyzing…": ("Analyzing…", "Đang phân tích…"),
    "Processing. You can continue inspecting images.": (
        "Processing. You can still inspect images.",
        "Đang xử lý. Bạn vẫn có thể xem ảnh.",
    ),
    "Capture or open an image first.": _OPEN,
    "Open or capture an image first.": _OPEN,
    "No image": _OPEN,
    "Select a local file.": (
        "Choose an existing file on this computer.",
        "Chọn một tệp có sẵn trên máy.",
    ),
    "Image file required.": (
        "Choose a PNG, JPG, BMP or WebP image.",
        "Chọn ảnh PNG, JPG, BMP hoặc WebP.",
    ),
    "Unsupported format.": (
        "Choose a supported image or video from the file picker.",
        "Chọn định dạng ảnh hoặc video có trong hộp mở tệp.",
    ),
    "Cannot decode image.": (
        "Check the image file or export a new PNG.",
        "Kiểm tra tệp ảnh hoặc xuất lại dưới dạng PNG.",
    ),
    "Cannot read image or frame.": (
        "Try another image or a readable video frame.",
        "Thử ảnh khác hoặc chọn khung hình có thể đọc được.",
    ),
    "Cannot read webcam": _CAMERA,
    "Cannot open camera.": _CAMERA,
    "No camera frame.": _CAMERA,
    "Open the camera first.": ("Turn on the camera first.", "Bật camera trước."),
    "Open the camera first. Only one recording at a time.": (
        "Turn on the camera and stop any current recording first.",
        "Bật camera và dừng bản ghi đang chạy trước.",
    ),
    "Recording failed": (
        "Check write access and free space in the recording folder.",
        "Kiểm tra quyền ghi và dung lượng trống của thư mục lưu video.",
    ),
    "Camera live. Keep the ruler coplanar and select Snap or Record.": (
        "Camera on. Keep the ruler flush with the measured face, then snap or record.",
        "Camera đang bật. Đặt thước cùng mặt phẳng đo rồi chụp hoặc quay.",
    ),
    "● Recording without audio. Stop to select a frame.": (
        "● Recording without sound. Stop to pick a frame.",
        "● Đang quay không âm thanh. Dừng quay để chọn khung hình.",
    ),
    "Camera off.": ("Camera off.", "Đã tắt camera."),
    "Calibrate or analyze first.": (
        "Calibrate the image or run an analysis before saving.",
        "Hiệu chuẩn ảnh hoặc chạy phân tích trước khi lưu.",
    ),
    "No proposed anchors.": (
        "Scan the ruler first or mark the ticks by hand.",
        "Quét thước trước hoặc tự chọn các vạch chuẩn.",
    ),
    "Confirm anchors first.": (
        "Check the highlighted marks and confirm the calibration.",
        "Đối chiếu các vạch được tô sáng rồi xác nhận hiệu chuẩn.",
    ),
    "Scan and confirm or select four corners.": (
        "Scan and confirm the ruler, or mark 4 reference corners.",
        "Quét và xác nhận thước hoặc chọn 4 góc chuẩn.",
    ),
    "Select two calibration marks first.": (
        "Enter a known distance in mm and mark its endpoints first.",
        "Nhập độ dài chuẩn theo mm rồi chọn hai đầu mút.",
    ),
    "Spacing must be positive.": (
        "Enter a distance greater than 0 mm.",
        "Nhập khoảng cách lớn hơn 0 mm.",
    ),
    "Two points required.": _TWO,
    "Exactly two endpoints required.": _TWO,
    "Pick two endpoints.": _TWO,
    "Check coordinates.": (
        "Choose two distinct points inside the image.",
        "Chọn hai điểm khác nhau trong ảnh.",
    ),
    "Select two opposite corners.": (
        "Pick two opposite corners inside the image.",
        "Chọn hai góc đối diện trong ảnh.",
    ),
    "Selection too small.": (
        "Select a larger area, at least 14 px on each side.",
        "Chọn vùng lớn hơn, mỗi cạnh ít nhất 14 px.",
    ),
    "Invalid ruler region.": (
        "Mark opposite corners around the ruler inside the image.",
        "Chọn hai góc đối diện bao quanh thước trong ảnh.",
    ),
    "Region too small.": (
        "Include a longer section and the full ruler width.",
        "Chọn đoạn dài hơn và lấy đủ bề rộng thước.",
    ),
    "Select a longer region.": (
        "Include more length along the ruler.",
        "Chọn đoạn dài hơn dọc theo thước.",
    ),
    "Cannot verify three cm marks. Select the full strip or use 4–5 anchors.": _MARKS,
    "Unclear spacing. Include three cm marks or manually pick two ticks.": (
        "Show 3 long cm marks or pick 2 ticks a known distance apart.",
        "Chọn vùng có 3 vạch cm dài hoặc tự chọn 2 vạch đã biết khoảng cách.",
    ),
    "Select at least three equally spaced marks.": (
        "Pick at least 3 equally spaced marks.",
        "Chọn ít nhất 3 vạch cách đều nhau.",
    ),
    "Anchors too close.": (
        "Choose marks farther apart and update the spacing in mm.",
        "Chọn các vạch xa nhau hơn rồi nhập lại khoảng cách theo mm.",
    ),
    "Check anchor order and spacing.": (
        "Pick consecutive, evenly spaced marks in one direction.",
        "Chọn các vạch liên tiếp, cách đều và theo cùng một chiều.",
    ),
    "Inconsistent anchors. Check for skipped ticks or retake.": (
        "Check for skipped ticks. Reselect in order or retake the photo.",
        "Kiểm tra xem có bỏ sót vạch nào không. Chọn lại theo thứ tự hoặc chụp lại.",
    ),
    "Anchors too oblique or outside calibration.": (
        "Use a straighter view and keep the segment between the reference marks.",
        "Chụp thẳng hơn và giữ đoạn đo trong phạm vi các vạch chuẩn.",
    ),
    "Camera plane requires at least four cm marks.": (
        "Include at least 4 long cm marks to estimate the plane.",
        "Chọn ít nhất 4 vạch cm dài để ước tính mặt phẳng.",
    ),
    "Cannot resolve transverse axis. Use four corners.": (
        "Cannot establish the crosswise scale. Mark 4 corners.",
        "Chưa xác định được tỉ lệ ngang. Chọn 4 góc chuẩn.",
    ),
    "Inconsistent tilt. Use four corners.": (
        "Tick angles disagree. Mark 4 reference corners instead.",
        "Các vạch nghiêng không đều. Hãy chọn 4 góc chuẩn.",
    ),
    "Excessive reprojection error.": (
        "Reference points do not line up. Check them or retake the photo.",
        "Các mốc chiếu lại bị lệch. Kiểm tra mốc hoặc chụp lại.",
    ),
    "Unstable projection.": _FLAT,
    "Excessive distortion. Retake straight on.": (
        "Too much distortion. Retake straight on.",
        "Ảnh bị méo nhiều. Chụp lại vuông góc với bề mặt.",
    ),
    "Select four corners around the rectangle in order.": _PLANE,
    "Reference too small or oblique.": (
        "Move closer and face the reference rectangle straight on.",
        "Đưa máy lại gần và chụp vuông góc với khung chuẩn.",
    ),
    "Degenerate plane.": _PLANE,
    "Outside projection domain.": (
        "Keep both endpoints inside the calibrated area.",
        "Chọn cả hai đầu mút trong vùng đã hiệu chuẩn.",
    ),
    "Outside reference plane.": _FLAT,
    "Segment too short for snapping.": (
        "Pick a longer segment or mark endpoints manually.",
        "Chọn đoạn dài hơn hoặc tự đánh dấu hai đầu mút.",
    ),
    "Too close to image boundary.": (
        "Leave more image around the edge or pick the points manually.",
        "Chừa khoảng trống quanh cạnh cần đo hoặc tự chọn điểm.",
    ),
    "No clear edge near selection.": (
        "Zoom in and pick a sharper edge.",
        "Phóng to và chọn cạnh rõ hơn.",
    ),
    "Weak or ambiguous edge. Zoom and pick manually.": (
        "Unclear edge. Zoom in and pick manually.",
        "Khó phân biệt cạnh. Phóng to rồi tự chọn điểm.",
    ),
    "Profile or resolution mismatch.": _REOPEN,
    "Another profile is active. Reopen the original.": _REOPEN,
    "Invalid grid.": (
        "Use 3–40 inner corners per direction and a square side between 0 and 1,000 mm.",
        "Mỗi chiều cần 3–40 góc trong. Cạnh ô phải lớn hơn 0 và nhỏ hơn 1.000 mm.",
    ),
    "Images must have equal resolution.": (
        "Use images with the same pixel width and height.",
        "Dùng các ảnh có cùng chiều rộng và chiều cao theo pixel.",
    ),
    "Poor grid coverage or high reprojection error. Retake.": (
        "Retake the grid at different angles and positions across the frame.",
        "Chụp lại bảng chuẩn ở nhiều góc và vị trí khác nhau trong khung hình.",
    ),
    "Insufficient clear edges.": (
        "Pick an area with a sharper boundary.",
        "Chọn vùng có đường biên rõ hơn.",
    ),
    "Insufficient inliers.": (
        "Frame the desired edge more closely to exclude clutter.",
        "Khoanh sát cạnh cần đo để loại các chi tiết xung quanh.",
    ),
    "Inconsistent edge direction.": (
        "Select one straight edge and exclude nearby corners.",
        "Chọn một cạnh thẳng, tránh lấy cả các góc lân cận.",
    ),
    "Too few arc samples.": (
        "Include more of the visible rim.",
        "Khoanh thêm phần vành đang thấy.",
    ),
    "Unstable ellipse. Select tighter bounds.": (
        "Draw a tighter box around the whole rim.",
        "Khoanh sát toàn bộ vành.",
    ),
    "Inconsistent edge, possibly background or shadow.": (
        "Exclude shadows and background edges from the selection.",
        "Khoanh lại để loại bóng đổ và đường biên của nền.",
    ),
    "Arc occluded. Face the opening directly and keep it visible.": (
        "Face the opening directly and keep the entire rim visible.",
        "Chụp chính diện miệng lỗ và giữ trọn vành trong ảnh.",
    ),
    "Invalid measurement.": (
        "Check that the measured length is positive and finite.",
        "Kiểm tra độ dài đo được. Giá trị phải hữu hạn và lớn hơn 0.",
    ),
    "Two independent images required with one matching measurement each, aligned and within anchors.": (
        "Use 2 separate photos. Mark the same length once per photo, along the ruler and between the marks.",
        "Dùng 2 ảnh riêng. Mỗi ảnh đo cùng một đoạn một lần, dọc thước và giữa các mốc chuẩn.",
    ),
    "Views disagree.": _VIEWS,
    "Views disagree. Review before use.": _VIEWS,
    "Undistort once before measuring. Save and reopen if needed.": (
        "Save your work. Reopen the original and correct distortion once before measuring.",
        "Lưu kết quả. Mở lại ảnh gốc và chỉ sửa méo một lần trước khi đo.",
    ),
    "PnP requires the original image.": (
        "Reopen the original image for camera pose estimation.",
        "Mở ảnh gốc để ước tính vị trí và góc máy.",
    ),
    "Save measurements and reopen before changing plane.": (
        "Save measurements and reopen the image before changing planes.",
        "Lưu kết quả rồi mở lại ảnh trước khi đổi mặt phẳng đo.",
    ),
    "Undistorted. Recalibrate the ruler.": (
        "Distortion corrected. Calibrate the ruler again.",
        "Đã sửa méo ảnh. Hiệu chuẩn lại thước.",
    ),
    "Geometry cleared.": ("Geometry cleared.", "Đã xóa các đường hình học."),
    "mode": ("Select a measurement mode and try again.", "Chọn chế độ đo rồi thử lại."),
    "Unknown action": (
        "Select a supported tool and try again.",
        "Chọn một công cụ được hỗ trợ rồi thử lại.",
    ),
    "Select opposite corners around the full ruler strip with at least three long centimetre marks.": (
        "Frame the full ruler width, including 3 long cm marks.",
        "Chọn hai góc đối diện, lấy đủ bề rộng thước và ít nhất 3 vạch cm dài.",
    ),
    "Pick two ticks at the entered spacing (default 10 mm).": (
        "Pick 2 ticks at the entered spacing. Default 10 mm.",
        "Chọn 2 vạch cách nhau đúng khoảng đã nhập. Mặc định 10 mm.",
    ),
    "Enter both side lengths. Pick four corners in order, starting along side 1.": (
        "Enter both lengths. Trace the 4 corners starting along side 1.",
        "Nhập hai kích thước. Chọn lần lượt 4 góc, bắt đầu dọc cạnh 1.",
    ),
    "Pick two high-contrast edges. Inspect the snapped line.": (
        "Pick 2 sharp edges and check where the line snaps.",
        "Chọn 2 cạnh rõ nét rồi kiểm tra vị trí đường đo tự bắt cạnh.",
    ),
    "Include three printed cm labels. Verify the anchors are 10 mm apart.": (
        "Include 3 printed cm labels. Verify the marks are 10 mm apart.",
        "Lấy đủ 3 số cm in trên thước. Kiểm tra hai mốc cách nhau 10 mm.",
    ),
    "Select ticks at the entered distance. Recalibration recomputes measurements.": (
        "Pick ticks at the entered distance. This recalculates existing lengths.",
        "Chọn hai vạch cách nhau đúng khoảng đã nhập. Các số đo cũ sẽ được tính lại.",
    ),
    "Verify the yellow anchors are 10 mm apart using printed labels. Otherwise use three equally spaced marks.": (
        "Check the yellow marks against the numbers for 10 mm spacing. Otherwise pick 3 evenly spaced marks.",
        "Đối chiếu số trên thước. Nếu hai mốc vàng không cách nhau 10 mm, hãy chọn 3 vạch cách đều.",
    ),
    "Measure only in the reference plane. Check a separate known length.": (
        "Stay on the reference plane. Check another known length.",
        "Chỉ đo trên mặt phẳng chuẩn. Kiểm tra bằng một độ dài khác đã biết.",
    ),
    "Calibrated. Pick endpoints in the same plane.": (
        "Calibrated. Pick both endpoints on the same plane.",
        "Đã hiệu chuẩn. Chọn hai đầu mút trên cùng mặt phẳng.",
    ),
    "Estimated plane • verify an independent perpendicular length.": _WARNINGS[
        "estimated_plane"
    ],
    "Axial calibration only. Transverse measurements are invalid.": _AXIS,
    "Select top-left and bottom-right bounds aligned with the STL.": (
        "Mark the top-left and bottom-right corners matching the STL view.",
        "Chọn góc trên trái và dưới phải khớp với hình chiếu STL.",
    ),
    "Select opposite corners around the edge with a small margin.": (
        "Mark opposite corners around the edge. Leave a narrow margin.",
        "Chọn hai góc đối diện bao quanh cạnh và chừa một khoảng nhỏ.",
    ),
    "Shift-click the image to pin a note.": (
        "Shift-click the image to pin a note.",
        "Giữ Shift và bấm vào ảnh để ghim ghi chú.",
    ),
    "Ctrl-click features in the project tree.": (
        "Ctrl-click features in the project tree.",
        "Giữ Ctrl và chọn các mục trong cây dự án.",
    ),
    "Select a line or profile in the tree.": (
        "Select a line or profile in the tree.",
        "Chọn một đường thẳng hoặc biên dạng trong cây dự án.",
    ),
    "Select opposite corners around the profile. Inspect the orange trace before export.": (
        "Frame the profile with 2 opposite corners. Check the orange trace before export.",
        "Chọn hai góc đối diện bao quanh biên dạng. Kiểm tra đường màu cam trước khi xuất.",
    ),
}


def warning(code: str, vi: bool) -> str:
    text = _WARNINGS.get(_ALIASES.get(code, code))
    return text[bool(vi)] if text else code


def _quality(message, vi):
    # Camera status joins suggestions with spaces. The quality panel uses bullets.
    prefix = ""
    for raw, translated in (
        ("Webcam • ", "Camera • "),
        ("● Recording • ", "● Đang quay • "),
    ):
        if message.startswith(raw):
            prefix = translated if vi else raw
            message = message[len(raw) :]
            break
    tips = []
    while message:
        key = next((key for key in _QUALITY if message.startswith(key)), None)
        if not key:
            return None
        tips.append(_QUALITY[key][vi])
        message = message[len(key) :]
        if message:
            sep = " • " if message.startswith(" • ") else " "
            if not message.startswith(sep):
                return None
            message = message[len(sep) :]
    return prefix + " • ".join(tips) if tips else None


def _flags(raw, vi):
    # Protect commas internal to the old UI's two long aliases.
    for text, key in _ALIASES.items():
        if ", " in text:
            raw = raw.replace(text, key)
    return " • ".join(warning(code, vi) for code in raw.split(", ") if code)


def friendly(message: str, vi: bool) -> str:
    """Format one original Studio message without touching numbers or paths."""
    vi = bool(vi)
    if message in _MESSAGES:
        return _MESSAGES[message][vi]
    if message in _WARNINGS or message in _ALIASES:
        return warning(message, vi)
    quality = _quality(message, vi)
    if quality:
        return quality
    if message.startswith(
        ("could not convert string to float:", "expected floating-point number but got")
    ):
        return (
            "Nhập một số, ví dụ 12.5. Bỏ phần đơn vị."
            if vi
            else "Enter a number such as 12.5 without units."
        )
    if message.startswith(
        ("invalid literal for int() with base 10:", "expected integer but got")
    ):
        return "Nhập số nguyên, ví dụ 4." if vi else "Enter a whole number such as 4."
    paths = {
        "Saved ": "Đã lưu ",
        "Recording saved to ": "Đã lưu video tại ",
        "Plane • ": "Mặt phẳng • ",
        "X only • ": "Chỉ trục X • ",
        "Saved DXF + CSV • ": "Đã lưu DXF + CSV • ",
        "Open a project inside ": "Mở dự án trong ",
        "Review save failed: ": "Không lưu được bản xem lại • ",
    }
    for key in sorted(paths, key=len, reverse=True):
        if message.startswith(key):
            suffix = message[len(key) :]
            if key == "Saved " and not re.search(r"[\\/]|\.\w+$", suffix):
                return message
            return (paths[key] + suffix) if vi else message
    if m := re.fullmatch(
        r"At least eight usable grid views required\. Found (\d+)", message
    ):
        n = m[1]
        return (
            f"Có {n}/8 ảnh bảng chuẩn dùng được. Chụp thêm ở góc khác."
            if vi
            else f"{n} of 8 usable grid views. Capture more angles."
        )
    if m := re.fullmatch(
        r"Pick (\d+) consecutive marks\. Enter mm per interval\. Results are projected along the ruler\.",
        message,
    ):
        n = m[1]
        return (
            f"Chọn {n} vạch liên tiếp. Nhập số mm mỗi khoảng. Chỉ đo dọc thước."
            if vi
            else f"Pick {n} consecutive marks. Enter mm per interval. Only lengths along the ruler are measured."
        )
    if m := re.fullmatch(
        r"(\d+) anchors • (\d+) ticks • ([-.\d]+°) • (estimated plane|axial only)\. Verify each yellow interval is 10 mm\.",
        message,
    ):
        mode = "mặt phẳng ước tính" if m[4] == "estimated plane" else "chỉ dọc thước"
        return (
            f"{m[1]} mốc • {m[2]} vạch • {m[3]} • {mode}. Kiểm tra mỗi khoảng vàng là 10 mm."
            if vi
            else message
        )
    if m := re.fullmatch(
        r"Axial projection • (affine|projective) • variation ([.\d]+%) • (?:cross-check ([.\d]+ mm)|use 4–5 marks for cross-checking)",
        message,
    ):
        model = "tỉ lệ đều" if m[1] == "affine" else "phối cảnh"
        tip = (
            f"sai số kiểm tra chéo {m[3]}" if m[3] else "chọn 4–5 vạch để kiểm tra chéo"
        )
        return f"Dọc thước • {model} • tỉ lệ thay đổi {m[2]} • {tip}" if vi else message
    if m := re.fullmatch(
        r"(Along ruler • )?(Check edge • )?([.\d]+ mm)   (.*)", message
    ):
        parts = [
            ("Dọc thước" if vi else "Along ruler") if m[1] else "",
            ("Kiểm tra cạnh" if vi else "Check edge") if m[2] else "",
            m[3],
            _flags(m[4], vi),
        ]
        return " • ".join(p for p in parts if p)
    if m := re.fullmatch(r"([.\d]+ × [.\d]+ (?:px|mm)) • cung (\d+%) • (.*)", message):
        return " • ".join(
            filter(
                None,
                [
                    m[1],
                    ("Cung thấy được " if vi else "Visible arc ") + m[2],
                    _flags(m[3], vi),
                ],
            )
        )
    if vi:
        if m := re.fullmatch(
            r"Added (\d+) images\. Select a view to calibrate\.", message
        ):
            return f"Đã thêm {m[1]} ảnh. Chọn ảnh để hiệu chuẩn."
        if m := re.fullmatch(r"(\d+) points • (.+)", message):
            return f"{m[1]} điểm • {m[2]}"
        if m := re.fullmatch(r"Line ([-.\d]+°) • (\d+) points", message):
            return f"Đường thẳng {m[1]} • {m[2]} điểm"
        if m := re.fullmatch(
            r"STL within 3 px: ([.\d]+%) • red = distant • shape only", message
        ):
            return f"STL lệch tối đa 3 px ở {m[1]} số điểm • đỏ là lệch xa • chỉ so hình dạng"
        if m := re.fullmatch(
            r"Median ([.\d]+ mm) • spread ([.\d]+ mm)( • review)?", message
        ):
            return f"Trung vị {m[1]} • độ phân tán {m[2]}" + (
                " • cần kiểm tra" if m[3] else ""
            )
    return message

# Từ video đến hồ sơ của từng vật

Bản phát triển có ba lệnh `video_twin`, `twin_state` và `twin_compare`. Dùng `--schema` để kiểm tra phiên bản đang chạy. Gói công khai 1.0.0-rc.19 chỉ có công cụ chọn khung `video`.

## Thử trong Studio

1. Đặt vật trên nền đơn sắc hoặc bảng ChArUco C01. Giữ lộ các mốc quanh vật. Quay một lượt đứng yên, một lượt nhìn nghiêng và một chu kỳ đóng mở chậm. Để trống khung giữa hai sản phẩm. Nếu có nhiều vật cùng loại, gắn mã riêng từng chiếc và giữ mã trong đường viền của vật.
2. Chọn **Video → Phân tích video và ảnh**. Có thể mở MOV, MP4, AVI, ảnh HEIC, JPEG hoặc dùng **Mở camera → Ghi hình → Dừng và xem video**. Khung xanh trên camera là gợi ý được cập nhật định kỳ. Chấm vàng chỉ vị trí mã nhìn thấy. Video ghi không có âm thanh. Mốc thời gian webcam ghi nhận lúc phần mềm nhận ảnh.
3. Chỉ xác nhận tỷ lệ in sau khi đo cả hai thanh 100 mm. Chỉ xác nhận đồng phẳng khi các chi tiết cần đo thật sự nằm cùng mặt với chuẩn. Khi có bộ phận nhô cao, để trống ô này. Để riêng mã vật và mã chuẩn. Với C01, mã vật có thể dùng 35–49 của DICT_4X4_50.
4. Mở **Review.html**. Chọn hồ sơ và lần xuất hiện. Dùng danh sách **Tìm phép đo** để về đúng khung, xem ảnh không vẽ, ảnh đường đo và đoạn phim. Mỗi nút ở mục mất dấu đưa tới ngay trước khoảng cần xem. Xem cả hai đầu đường đo, cả phần bị tay che và các mốc màu cam được giữ riêng để kiểm tra.
5. Với vùng bị bỏ sót, chọn **Khoanh vùng chi tiết** hoặc mở **Ảnh chưa tách được vật**. Bấm hai góc đối diện rồi **Thêm vùng**. Phần mềm tìm hai cặp cạnh gần song song và thử giao của các trục. Góc là góc nhọn trên ảnh. Khung khoanh chỉ giới hạn phạm vi tìm kiếm. Vùng chưa có hồ sơ được lưu riêng.
6. Kiểm tra các điểm nối. Ghép bằng cách nhập cùng mã sản phẩm, tách bằng số khung và một mã khác. Đổi tên đơn thuần vẫn giữ cảnh báo nhận dạng. Có thể thu hồi xác nhận chuẩn. Tải JSON chỉnh sửa vào thư mục media và chọn **Nạp chỉnh sửa**. Bản mới ghi liên kết cũ bị thu hồi và số đo cần kiểm tra lại. Giữ các thư mục cũ nếu còn cần tra nguồn.

Khi ghi hình, Studio theo dõi sự thay đổi phối cảnh của bảng trong phiên hiện tại. Dịch bảng, xoay phẳng hay phóng to đơn thuần không chứng minh đã có thêm góc dựng hình. Nếu chỉ thấy vạch thước, cần xác nhận bước chia. Các lời nhắc khi quay không cấp quyền dùng mm.

Ở mục **Chuyển động tương đối**, chọn khoảng rồi kéo thanh trượt theo mốc thời gian. Bấm **Đổi chiều** nếu có để kiểm tra khung tương ứng. Mỗi mô hình có mốc đầu riêng. Không cộng các khoảng hoặc nối qua chỗ mất dấu. Với vùng góc tự chọn trên video, có thể bật theo dõi 24 khung mỗi phía. Sau khi nạp bản chỉnh sửa, mở **Kiểm tra góc trong vùng tự chọn** để xem từng cặp đường thực tế.

Khi cùng vật xuất hiện lại, xem **Các trạng thái kích thước bao** trong `Review.html`. Bấm từng lần xuất hiện để kiểm tra đường đo. Hai kích thước bao khác nhau chưa cho biết cơ cấu đi từ trạng thái này sang trạng thái kia bằng cách nào.

Để đối chiếu hai lượt quay hoặc bộ ảnh, chọn **So báo cáo…**, chọn hai tệp `evidence.json` khác nhau rồi bấm **Đối chiếu**. Trong `Compare.html`, chọn cặp ảnh và đổi giữa **Ảnh gốc** và **Đường đo**. Kiểm tra đúng chiếc, đúng chi tiết, cùng mặt và cùng tư thế, nhất là khi có cảnh báo phản chiếu, tay che hoặc vật chạm mép ảnh. Giữ cả hai thư mục nguồn để các liên kết còn hoạt động.

Mỗi lần chạy tạo thư mục mới. Đường dẫn mặc định là thư mục `Argoptes` bên trong `ARGOPTES_MEDIA`. Với máy dùng ổ video riêng, đặt biến này, `ARGOPTES_DATA`, `TEMP` và `TMP` trên ổ đó trước khi mở ứng dụng. Studio có thể chép tệp ngoài thư mục làm việc vào một thư mục nhập mới sau khi người dùng chọn. CLI chỉ đọc đường dẫn trong thư mục media.

## Giao diện cho Agent

Tệp ví dụ sau dùng đường dẫn giả định bên trong thư mục media đã cấu hình.

```json
{
  "path": "D:/Media/take.mov",
  "views_per_appearance": 12,
  "include_frames": [9, 20],
  "details": [{"frame": 20, "label": "lever", "roi": [0.21, 0.17, 0.79, 0.65]}]
}
```

```powershell
$receipt = .\Argoptes.exe video_twin take.json | ConvertFrom-Json
Invoke-Item -LiteralPath $receipt.review
$query = @{ receipt = @{ report=$receipt.report; sha256=$receipt.sha256; manifest_sha256=$receipt.manifest_sha256 }; product='Product_001'; frame=20 }
$query | ConvertTo-Json -Depth 6 | .\Argoptes.exe twin_state -
```

Trong mã nguồn dùng `python src/eyes_cli.py` thay cho tên chương trình. MCP nhận cùng đối tượng tùy chọn qua `engineering_eyes`. Lấy ảnh bằng `eyes_image`, lớp `sheet` hoặc `map1` đến `mapN`. Dùng `photos` là danh sách đường dẫn thay cho `path` để phân tích ảnh theo thứ tự. Mỗi ảnh có lần xuất hiện riêng. Chỉ nối sau khi kiểm tra danh tính.

- Dùng chỉ số khung bắt đầu từ 0. `views_per_appearance` mặc định 8, từ 1 đến 30. Tối đa 40 khung chi tiết trên mỗi lần xuất hiện sau khi tính các yêu cầu bổ sung. Đánh dấu `details` bằng tọa độ tương đối trái, trên, phải, dưới trong ảnh đã xoay đúng chiều. Có thể gắn `appearance` đã biết. Tối đa 48 vùng mỗi lần quay.
- `tracks.json` lưu vùng phát hiện trên bản thu nhỏ và đồng hồ trình chiếu. Mỗi clip MP4 là đoạn xem lại câm, cạnh dài tối đa 960 px, có thể thấy cả hai vật nếu chúng xuất hiện đồng thời. Ảnh PNG lưu lưới điểm ảnh đã giải mã ở kích thước gốc. Dữ liệu HDR dùng lớp nền, chuyển sang BGR 8 bit. Giữ tệp gốc để kiểm tra màu và siêu dữ liệu.
- `Geometry` lưu biên dạng, hộp bao, các trục, elip, mốc chuẩn, điểm kiểm tra, độ nhạy và số đo. `Measurements` chứa ảnh có đường đo. `Details` lưu các vùng do người xem chỉ định. `Motion` chứa chuỗi quan sát từng cửa sổ. `DigitalTwin.json` giữ nguồn, thời điểm, phiên bản, thuộc tính chưa biết và lịch sử sản phẩm. `manifest.json` ghi mã băm các tệp. Lưu cả hai mã băm trong biên nhận riêng biệt.
- `conditional_observations` là các số đo đủ điều kiện dưới giả định đã nêu. `board_projection` chỉ là hình chiếu lên bảng. Các vòng có trục lớn và trục nhỏ biểu kiến. Không xem chúng là đường kính thật. Khi chuẩn bị khuất, mốc theo dõi từ hai phía chỉ cung cấp hình chiếu chẩn đoán.
- `current_state` luôn để trống vì đây là bản ghi. `at_frame` và `envelope_at_frame` cần bằng chứng đúng khung. `latest_prior` thuộc quá khứ. Nếu tay che hoặc mã trùng, cần kiểm tra danh tính trước khi dùng dữ liệu.
- Khi nối các buổi quay, dùng `captured_at` kèm múi giờ. Mỗi mục `links.Product_001` chứa `report`, `sha256`, `manifest_sha256`, `product` của lần trước và `same_item_verified` sau khi xác minh cùng vật. Không suy ra trình tự thời gian từ thứ tự xử lý. Một tệp đã dùng cần cập nhật bằng `revision` thay vì tự nối với nó.
- Trường `details[].follow_frames` nhận bán kính 1–60 khung trong một lần xuất hiện đã chọn bằng `appearance`. Mặc định tắt. `follow.samples` dùng tọa độ của clip xem trước và góc nhọn nhìn thấy. Cần kiểm tra hai đường trên từng ảnh. Không gán góc này cho khớp thật khi tay che hoặc vùng chọn không tương ứng với thân và cần. `twin_state` giữ riêng `follow_at_frame` và `projected_arc_at_frame`. Dữ liệu ở đợt ghi khác hoặc ở khung trước không mô tả trạng thái hiện tại.
- Đọc thêm về [kiểm tra chuẩn, thước và nhiều góc nhìn](VIDEO_METRIC.md), [chuyển động](VIDEO_MOTION.md) và [vòng](VIDEO_RINGS.md). Với cơ cấu chuyển động dùng `moving: true` cho phép đo hình học. Phép đo tĩnh 3D cần điểm tương ứng, thị sai và góc kiểm tra. Cơ cấu đang thay đổi tư thế không thỏa mô hình này. Phần mềm không ghi CAD. Vật liệu, lực, giới hạn cơ khí và dung sai lắp ghép cần nguồn độc lập.

### Đọc trạng thái, chuyển động và đối chiếu

- `envelope_model` nhóm các lần xuất hiện trong một hồ sơ có mã vật hoặc danh tính đã duyệt. Mỗi lần cần ít nhất ba khung có cặp số đo dài và rộng `verified_plane` đủ điều kiện. Khoảng biến thiên từng chiều tối đa 0,50 mm. Các trung vị trong nhóm phải cách nhau không quá 0,50 mm trên cả hai chiều. Để tách nhóm cần chênh hơn 1 mm ở ít nhất một chiều. Khi mơ hồ, xem `sequence[].reason`. `changes` lấy lần sau trừ lần trước giữa hai trạng thái khác nhau liền kề, không nối qua lần thiếu dữ liệu. `common_width_mm` chỉ gợi ý bề rộng ổn định giữa nhiều nhóm.
- Mỗi cửa sổ ngắn có tối đa 32 khung. Khi theo dõi tự động, phần mềm còn thử chuyển động trượt hoặc quay liên tục trên 33–160 khung liền nhau với cùng điều kiện chuẩn. Kiểm tra phần cuối chuỗi, `baseline_frame`, `reversal_frames` và `end_offset`. Các cửa sổ ngắn bị thay thế nằm trong `superseded_windows` để đối chiếu. `plane_motion_estimate` vẫn là ước lượng. Với chuỗi dài từ 48 khung thiếu chuẩn, `projected_ellipse_phase` ước tính góc theo đường elip khi máy và đế đứng yên, phối cảnh yếu. Chưa xác định được trục 3D hay giới hạn cơ khí.
- `twin_compare` nhận `left` và `right`, mỗi bên là biên nhận có `report`, `sha256`, `manifest_sha256`. Lọc bằng `left_product`, `right_product`, `left_frame`, `right_frame` và `limit` từ 1 đến 100 cặp, mặc định 12. Thứ hạng dựa trên hình ảnh. Chênh lệch tuyệt đối trong `Comparison.csv` chỉ dùng để chẩn đoán. Xem `left_scope` và `right_scope` trong `comparison.json` vì cặp có thể chứa hình chiếu lên bảng. Phép đối chiếu không cấp thêm số đo đủ điều kiện.

## Kết quả kiểm thử bản thử nghiệm

| Phép thử | Kết quả | Giới hạn |
|---|---|---|
| 15 vật lần lượt, quay lại, hai vật cùng xuất hiện, đồng hồ ngắt | 22/22 khoảng xuất hiện đúng, 191 khung nguồn, 195 khung trong các đoạn xuất | Video dựng có nhãn. Có khung được dùng trong hai clip |
| 24 clip mô phỏng, 2 tiêu cự, 2 điều kiện sáng, 6 tình huống | 24/24 cắt đúng. Sai số trung bình 0,014 mm và lớn nhất 0,044 mm trên 24 kích thước tấm theo biên ngoài vùng tô | Theo khoảng giữa tâm pixel như phép thử cũ, sai số trung bình 0,250 mm và lớn nhất 0,290 mm. Sai lệch trượt trung bình 0,016 px trên 68 vị trí, trục vòng 0,138 px trên 48 trục |
| 72 clip tấm phẳng để phát triển | Tăng từ 308 lên 374/432 kích thước trong ±0,50 mm. 63/72 clip có kết quả | Sai số tuyệt đối trung bình 0,020 mm. Lớn nhất 0,312 mm |
| 72 clip kiểm tra lại | 198/216 khung phát hiện vùng vật, 60/72 clip có kết quả. Tăng từ 314 lên 356/432 (82,4%) | Trung bình 0,025 mm. Lớn nhất 0,387 mm |
| 72 clip có hai bề mặt xám, 36 clip thiếu sáng | 209/216 khung phát hiện vật, 58/72 clip có kết quả. Tăng từ 292 lên 346/432 (80,1%) | Trung bình 0,025 mm. Lớn nhất 0,460 mm. Đã dùng lại sau lượt thử đầu |
| 24 phiên mô phỏng mới với mã riêng từng vật | 480/480 khung đúng vật, 96/96 lượt đúng ranh giới, 24/24 lượt quay lại đúng hồ sơ. 824/840 kích thước trong ±0,50 mm, 16 bỏ trống. Không cấp mm cho 60 khung thiếu chuẩn | Trung bình 0,021 mm, P95 0,057 mm, lớn nhất 0,478 mm. Trạng thái đối chiếu bằng khung nguồn và khoảng xuất hiện. Chưa chứng minh tự phân loại độ mở |
| 3D tĩnh, khoảng thật mô phỏng 50 mm, nhiễu 0,25 px | 48/48 phép đo có kết quả, phân vị 95 ở 0,176 mm. Chặn 48/48 lần cố ý dịch mốc kiểm tra | Nội chuẩn đã biết, ba camera mô phỏng |
| Bốn chuỗi RBO có vùng theo dõi chỉ định | Có giả thuyết cho ngăn kéo và cửa tủ. Sai số góc cửa trung bình 2,25° ở ảnh gốc, 2,12° ở clip nén H.264 | Kìm và thước gấp chưa đạt. Chưa kiểm chứng hành trình thật bằng mm |
| Bấm móng tay 4K, 973 khung, 11 ảnh | Phát hiện vùng ở 961 khung, bám vào hồ sơ chính 955 khung, 4 chỗ nối cần xem. 7 ảnh có vùng vật tự động | Không có phép đo vật lý độc lập. Không có kích thước đủ điều kiện cho CAD |
| Bản Windows, 24 phiên mô phỏng khác với mã vật | Đúng 96/96 lượt, 24/24 lần quay lại. Đạt 820/840 kích thước trong ±0,50 mm, 20 mục bỏ trống. Giữ trống cả 60 khung thiếu chuẩn | Trung bình 0,021 mm, P95 0,061 mm, lớn nhất 0,171 mm trên 820 số đã trả |

### Đối chiếu video và ảnh của bấm móng tay

Với cài đặt mặc định, bản Windows xử lý 973 khung trong 52 giây, dùng khoảng 569 MiB bộ nhớ ở đỉnh trên máy thử. Tám khung đại diện và bảy ảnh có vùng vật tạo 56 cặp. Cặp đứng đầu gồm khung 0 và ảnh 4, trùng biên 79,4%. Chênh lệch chiều dài và rộng chiếu lần lượt là 0,861 và 0,297 mm. Tỷ lệ trùng biên không phải xác suất cùng vật.

Sau khi chỉ định thêm 12 khung và tăng số khung tự chọn lên 14, có 182 cặp. Khung 18 và ảnh 4 lên hạng 2 từ hạng 34 khi chỉ so tỷ lệ dài rộng. Hai khung đứng đầu gần như trùng nhau. Chênh lệch chiều dài giảm xuống 0,701 mm nhưng trục nhỏ vòng ngoài tăng từ 1,005 lên 1,944 mm. Chỉ dùng để chọn góc cho người xem kiểm tra. Trên 24 ca ghép hình mô phỏng, dùng đường viền chọn đúng 24 cặp so với 19 cặp khi chỉ dùng tỷ lệ dài rộng.

Để chấm lại chương trình đã đóng gói, đặt `ARGOPTES_MEDIA` tới thư mục video rồi chạy `python tests/benchmark_twin_packaged.py --exe <đường_dẫn_exe>`. Thêm `--audit <thư_mục_đã_chấm>` để tạo lại đầu vào và đối chiếu từng tệp, mã kiểm tra và bảng điểm. Dùng cùng môi trường kết xuất để tái lập đúng dữ liệu nén. Với 24 phiên mới từ hạt giống 28031974, 17 vật quay lại có đủ hai trạng thái. Cả 17 có chênh lệch chiều dài đúng trong ngưỡng, sai số trung bình 0,023 mm, cao nhất 0,096 mm. Đây là hai lần quan sát rời nhau, chưa đo hành trình trong khoảng vắng mặt.

Mỗi video tấm phẳng được chấm ở ba khung, mỗi khung hai kích thước. Bộ thử chạy nhận diện, tìm biên và đo trên các khung này với điều kiện đồng phẳng và đúng tỷ lệ đã biết. Nó không chấm danh tính và thời gian cắt đoạn. Tăng số khung của một tấm không tăng số vật độc lập. Ở bài thử cắt đoạn riêng, hàm vẽ hình chữ nhật của OpenCV tô cả hai đầu, tương ứng 337 × 129 pixel ở 4 pixel/mm. Giữ đồng thời phép so theo bề rộng vùng tô (84,25 × 32,25 mm) và theo khoảng tâm hai pixel đầu cuối (84 × 32 mm). Cả hai vẫn phải qua ngưỡng ban đầu.

### Các phương án đã thử

Các kết quả sau được ghi ở vòng phát triển trước khi thêm kiểm tra độ nhạy trên nhiều khung.

- Bỏ 1% cực trị tăng số lỗi vượt 0,50 mm từ 4 lên 9 trên cùng 212 kích thước phát triển. Đã loại phương án đó. Bộ đo chuyển sắc trên 232 kích thước kiểm tra lại giảm sai số từ 0,169 xuống 0,123 mm, từ 7 lỗi vượt ngưỡng xuống 0.
- Dùng riêng vùng sáng phẳng làm xuất hiện sản phẩm giả trên bảng thật. Bộ dò mới đòi vùng gần chữ nhật che đồng thời phần đen và trắng trên bảng. Khi đo, kiểm tra đến 72 lát cắt vuông góc trên mỗi cạnh. Lọc các lát đi qua nhiều đường in. Với vật xám chỉ dùng biên đã được kiểm tra cả bốn phía. Mặt phản quang và ít tương phản vẫn thường thiếu kết quả.
- Trên cùng 232 kích thước kiểm tra lại, cách mới giảm sai số tuyệt đối trung bình từ 0,123 xuống 0,038 mm. Cả 232 vẫn có kết quả, 29 trường hợp tăng sai số. Đo được thêm 82 kích thước. Trên 292 kích thước của bộ mới, dùng cực trị cùng đường viền khởi tạo cho sai số trung bình 0,131 mm với 3 số vượt ngưỡng. Bộ đo mới còn 0,031 mm với 0 số vượt ngưỡng.
- Bộ mới được tạo trước khi đánh giá thuật toán độ sáng. Sau khi chạy lần đầu đã sửa cách chọn góc bảng theo lỗi khớp trên các mốc huấn luyện do một bài kiểm tra 3D riêng phát hiện hồi quy. Chạy lại đúng 72 clip cho cùng 292 kết quả, sai số trung bình từ 0,03098 lên 0,03112 mm. Đây là kiểm thử tái lập trên mô phỏng. Cần thêm dữ liệu thực độc lập.

### Thay đổi sau khi kiểm tra lại

Dò lại bằng lát ngắn ở chỗ mép vật gần mực in, kiểm tra đỉnh sáng tối đầu tiên và dùng [kiểm tra độ nhạy trên chuỗi hình](VIDEO_METRIC.md). Giữ nguyên mức 0,50 mm. Trên tập phát triển, ban đầu đạt 308/432, sau khi thêm lát ngắn và kiểm tra lặp đạt 362/432, sau khi xét đỉnh đầu tiên đạt 374/432. Tổng ba bộ đạt 1.076/1.296 (83,0%) so với 914/1.296 (70,5%). Tính cả 220 vị trí thiếu, không có số đã trả vượt ngưỡng. Trong 908 vị trí có kết quả cả hai lần, 14 sai số tăng hơn 0,00001 mm, trong đó mức tăng lớn nhất là 0,290 mm. Có 6 vị trí cũ mất kết quả trên clip 042 của bộ có hai bề mặt xám do hình chiếu dao động quá mức. Những số liệu này đánh giá thuật toán biên trên mô phỏng, không phải chứng nhận đo lường.

Chạy `tests/benchmark_twin_sessions.py --holdout` cho phép thử 24 phiên. Mỗi phiên có ba vật và bốn khoảng riêng, một vật xuất hiện lại với độ mở khác. Sáu mục thiếu ở phiên 10 vì bảng chuẩn không qua kiểm tra. Mười mục thiếu ở phiên 11 do biên không ổn định.

`tests/benchmark_twin_states.py` kiểm tra 10 chuỗi mô phỏng, gồm trạng thái lặp, đổi chiều rộng, chênh lệch mơ hồ và khoảng thiếu chuẩn. Thêm `--replay <thư_mục_holdout>` để chấm lại hồ sơ đã lưu. Khi dùng lại cùng dữ liệu mô phỏng, phần mềm phân biệt đúng hai trạng thái và tính đúng chênh lệch trong ngưỡng ở 17/24 phiên. Bảy phiên thiếu dữ liệu ở một lần xuất hiện. Sai số lớn nhất của chênh lệch chiều dài trong 17 cặp là 0,073 mm.

### Đổi sản phẩm tại cùng vị trí mà không gắn mã

Chạy `tests/benchmark_twin_unmarked.py` và chạy lại với `--seed 461774`. Hai lần này chỉ chấm định vị, cắt đoạn và đề xuất đối chiếu. Mỗi vật là một tấm phẳng có màu riêng. Đặt cạnh nhau trên trục thời gian, không chèn khoảng trống. Mốc ChArUco trên nền vẫn xuất hiện ở một phần các cảnh.

- Lần đầu bỏ mã vật, tách đúng 88/96 khoảng ở 24 phiên. Bốn đoạn đã trộn hai vật. Dấu vết màu của từng vật ổn định nhưng chuyển đột ngột ở điểm cắt.
- So ba khung liên tục mỗi phía, kiểm tra màu chuẩn hóa theo tổng cường độ, chặn khi tay gần hoặc bị cắt khung. Sau thay đổi, 96/96 khoảng chính xác và đề xuất đúng 24/24 lần quay lại trên cùng tệp. Kết quả lặp lại trên 24 phiên với hạt giống mới. Mỗi lượt trả về một hồ sơ tạm riêng. Phải xem hai ảnh để quyết định có phải cùng chiếc.
- Khi thấy `boundary=appearance_colour_change`, kiểm tra mặt sau khác màu hoặc nguồn sáng đổi màu. Hai vật trùng màu và dáng vẫn có thể bị ghép nhầm. Nếu cần nhận dạng từng chiếc, dùng mã vật riêng. Kiểm tra tách đoạn, theo dõi cơ cấu và đo kích thước được báo riêng.

Chạy `tests/verify_twin_stress.py --keep`, `tests/benchmark_twin_plates.py --suite both --keep` và `tests/benchmark_twin_plates.py --suite blind --keep` để lưu lại clip và bảng điểm. Các tệp `tests/verify_video_*.py`, `verify_twin_scenes.py` và `verify_studio_video.py` kiểm tra thêm thời gian, ghép nhầm, thu hồi chuẩn, sai mốc, camera mô phỏng và lưu lại phiên bản. Chưa có 24 buổi quay thực độc lập từ điện thoại và webcam. Mốc 80% và độ chính xác hành trình ±0,20 mm còn cần kiểm chứng. Với chi tiết lắp ghép phải dùng dung sai thiết kế và phép đo độc lập.

## Cơ sở kỹ thuật

Dùng mốc [ChArUco](https://docs.opencv.org/4.13.0/df/d4a/tutorial_charuco_detection.html) để kiểm tra hình học mặt phẳng. Thiết kế đa góc dựa trên nguyên lý [Structure-from-Motion](https://openaccess.thecvf.com/content_cvpr_2016/papers/Schonberger_Structure-From-Motion_Revisited_CVPR_2016_paper.pdf). Phần chuyển động tham khảo [kiểm tra độ cứng tương đối](https://openaccess.thecvf.com/content_ICCV_2017/papers/Ji_Maximizing_Rigidity_Revisited_ICCV_2017_paper.pdf) và dùng chuỗi thật của [RBO](https://tu-rbo.github.io/articulated-objects/). Giữ riêng bằng chứng và lịch sử theo tinh thần [W3C PROV](https://www.w3.org/ns/prov). Cần tách độ phân tán nội bộ khỏi độ không đảm bảo đo theo [JCGM GUM](https://www.bipm.org/en/doi/10.59161/jcgm100-2008e).

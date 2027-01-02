# Đọc kết quả đo từ video

Mỗi lần vật xuất hiện có một hồ sơ hình học riêng. Đối chiếu đường đo trên ảnh gốc với `frame`, `time_s`, `feature` và `endpoints`. Tọa độ ảnh là pixel trên ảnh đã giải mã, gốc ở góc trên trái. Ảnh tĩnh có `time_s = null`. Chỉ dùng các dòng trong `conditional_observations` theo đúng phạm vi của từng dòng. Mảng rỗng nghĩa là chưa có kích thước đủ điều kiện.

| `scope` | Cách đọc |
|---|---|
| `image_contour` | Chiều dài và chiều rộng hộp chữ nhật xoay có diện tích nhỏ nhất bao quanh đường viền nhìn thấy, tính bằng px. |
| `image_segment` | Độ dài đoạn giữa hai đầu mút do người đo đánh dấu, theo pixel gốc. |
| `board_projection` | Chiếu từng điểm của đường viền xuống mặt bảng, sau đó tìm hộp chữ nhật trên mặt này. Đơn vị mm theo mẫu in. Vật nhô cao, tay che hoặc bóng đổ có thể làm sai kích thước. Chỉ dùng để khảo sát. |
| `verified_plane` | Kích thước hộp hoặc khoảng cách giữa hai mốc trên mặt đã xác nhận đồng phẳng. Hãy kiểm tra cả hai đầu vật và độ khít của đường viền. |
| `spatial_estimate` | Ước lượng khoảng cách 3D giữa hai mốc. Còn giả định về mốc, camera, độ nhạy hoặc bản in. |
| `verified_static` | Khoảng cách 3D giữa hai mốc được nhận diện trên cùng vật đứng yên so với bảng, đã qua kiểm tra ở góc máy khác. |
| `ruler_axis` | Khoảng cách dọc cạnh chia vạch đã kiểm tra riêng trong khung này. Không dùng cho chiều ngang hoặc vật nhô cao. |

`length` là cạnh dài và `width` là cạnh ngắn. Đường đo hộp nối trung điểm hai cạnh đối diện. Hai điểm này có thể ở ngoài vật lõm hoặc mép cong. Hộp xoay theo đường viền nên hai cạnh có thể đổi vai trò khi vật gần vuông. `constraints` ghi trung vị và khoảng biến thiên các hình chiếu trong cùng lần xuất hiện. Không suy ra khớp, cữ chặn, chiều sâu hoặc dung sai chế tạo từ hộp bao.

## Mặt phẳng và tỷ lệ

Mặc định dùng bảng C01 có 7 × 10 ô, cạnh ô 24 mm, cạnh mã 16 mm, từ điển `DICT_4X4_50`, ô trên trái màu đen. Cấu hình `charuco` nhận `size`, `square_mm`, `marker_mm`, `legacy`. Đặt `board` thành `false` để tắt dò bảng. Kiểm tra kích thước in theo cả hai trục trước khi đặt `print_verified` thành `true`. Chỉ đặt `verified_plane` thành `true` nếu toàn bộ đường viền cần đo thật sự cùng mặt phẳng với các mốc. Ví dụ, mép trên của tấm dày đặt trên giấy nằm cao hơn mốc trên giấy.

Bộ đo giữ riêng mỗi giao điểm thứ tư theo thứ tự ID, bắt đầu từ phần tử thứ hai. Khi có dưới 12 giao điểm nhưng còn ít nhất bốn mã, bộ đo giữ riêng toàn bộ bốn góc của từng mã kiểm tra. Mốc kiểm tra không tham gia khớp mô hình hoặc chọn hiệu chỉnh. Các điểm trên cùng bản in vẫn có thể cùng sai tỷ lệ.

Khi khoảng cách giữa các giao điểm kề nhau đạt từ 36 px và có đủ mốc, bộ đo xét 16 điểm trên vòng tròn bán kính 5 px quanh giao điểm. Thành phần điều hòa bậc hai giúp phân biệt giao điểm bàn cờ với cạnh đơn. Chỉ loại mốc trên tập khớp nếu còn ít nhất 12 mốc và 85% tập đó. So sánh sai số khớp trên cùng nhóm mốc còn lại để chọn giữa vị trí ban đầu và vị trí sau làm trơn rồi tinh chỉnh dưới pixel. Mọi mốc kiểm tra được giữ nguyên danh sách và dùng chung phương pháp định vị đã chọn. `excluded_mm`, `original_px` và `corner_localization` lưu dấu vết quyết định.

Với ít nhất 12 giao điểm dùng để khớp, bộ đo thử hiệu chỉnh cục bộ bằng hàm Gaussian có độ rộng một ô. Bốn nhóm kiểm tra nội bộ trên tập khớp phải cho sai số trung bình ban đầu từ 0,10 mm và mức giảm ít nhất 10%. Bộ đo cũng kiểm soát độ dốc của hiệu chỉnh để bảo đảm ánh xạ ngược ổn định. Đây là hiệu chỉnh cục bộ của mặt tham chiếu. Không tái sử dụng nó như cấu hình ống kính, cho mốc nhô cao hoặc cho khung khác.

- `linear_holdout_mm` và `holdout_mm` ghi sai số lớn nhất ở các mốc giữ riêng trước và sau hiệu chỉnh. `holdout_px` là sai số lớn nhất khi chiếu ngược về ảnh gốc.
- `nominal` yêu cầu tất cả mốc khớp và mốc kiểm tra đạt ngưỡng mm. `valid` còn cần sai số chiếu ngược ở tất cả mốc kiểm tra không quá 2 px. Nếu chỉ đạt `nominal`, chỉ có thể xem hình chiếu tham khảo. Khi cả hai đều sai, chỉ giữ số đo pixel cho đường viền đó.
- Ngưỡng mặc định là 0,5 mm, hoặc 0,2 mm khi `moving` là `true`. `limit_mm` có thể đặt ngưỡng chặt hơn. Đây là tiêu chí sàng lọc. Độ chính xác thực trên vật chưa được xác nhận.
- `sensitivity_mm` dùng hai lần độ lệch điểm ảnh giả định `sd_px` (mặc định 0,5 px), nhân với hệ số phóng đại cục bộ lớn nhất và hệ số thu nhỏ nếu còn dùng đường viền ảnh xem trước. Chỉ số này bỏ qua sai số phân vùng có hệ thống.
- Đường viền bị cắt, ở gần tay, ngoài bao lồi mốc khớp, quá nhạy hoặc mâu thuẫn giữa các góc máy đều cần kiểm tra lại. Nếu khoảng biến thiên của một kích thước vượt ngưỡng, bộ đo loại cả hai kích thước khỏi danh sách đủ điều kiện.
- Khi thiếu bảng giữa hai khung đủ chuẩn, bộ đo có thể lần theo các mốc từ cả hai phía trong phạm vi 1,5 giây mỗi phía. Phải khớp được cả hai hướng và hai kết quả phải nhất quán. Các khung này chỉ có hình chiếu tham khảo. Đặt `propagate_plane` thành `false` để tắt.

### Biên tấm gần chữ nhật

`luma_midpoint` tìm trung điểm chuyển độ sáng theo pháp tuyến. Dùng dấu tương phản cục bộ vì cạnh có thể giáp ô trắng hoặc đen. Loại lát không đủ tương phản, nhiều lần cắt ngưỡng hoặc đổi chiều lớn. Kiểm tra số lát, độ trải và độ phân tán trên từng cạnh trước khi chấp nhận đủ bốn cạnh. Nếu không đạt, có thể dùng `chroma_midpoint` với vật có màu rõ hoặc `extrema` trên đường bao. Không dùng vùng xám dự kiến làm căn cứ trả mm có điều kiện khi thiếu bằng chứng bốn cạnh. `geometry[].native_edges` cho biết phép đo có biên trên ảnh gốc, còn `samples[].native_refined` mô tả riêng bước tách đường bao. Hai trường này có thể khác nhau.

Nếu cạnh trên nền in có quá ít lát đơn điệu trong khoảng ±0,95 mm, thử lại ở ±0,62 mm. Khi vẫn thất bại, thử dừng trước lần đảo chiều rõ đầu tiên để không lẫn mép vật với mực in. Nhánh này đòi ít nhất 32 lát, độ lệch tuyệt đối trung vị ≤0,10 mm, phân vị 85 của độ lệch ≤0,21 mm và độ dịch trung vị ≤0,35 mm. Xem `edge_support` để biết bán kính và cờ `first_peak`. Đây là kiểm tra sự đồng thuận giữa các lát. Cạnh in thẳng hoặc bóng có thể gây sai lệch chung.

### Kiểm tra độ nhạy trên chuỗi hình

Chỉ dùng lựa chọn `repeated_luma` cho tấm gần chữ nhật, mục tiêu tổng thể 0,50 mm, không có `sd_px` chỉ định và không khai báo chuyển động. Khi tổng độ nhạy hai mép theo pixel vượt 0,50 nhưng không quá 0,75 mm, thử thêm các phép kiểm tra sau trên bốn cạnh. Lát rút ngắn, nhánh đỉnh đầu tiên, ảnh đơn lẻ và mép thiếu tương phản không được dùng cho lựa chọn này.

1. Đặt ngưỡng ở 30% và 70% độ tương phản thay cho 50%. Cần tìm được đúng một giao điểm trên ít nhất 85% số lát đã hợp lệ cho mỗi thử nghiệm. Chia dọc cạnh thành bốn nhóm. Cần ít nhất ba nhóm có từ bốn lát hợp lệ.
2. Với từng cạnh, lấy giá trị lớn nhất giữa độ lệch trung vị khi đổi ngưỡng, độ lệch trung vị từng nhóm, phân vị 85 của sai lệch vị trí và một mức sàn bằng thang mm/px cục bộ chia √12 theo giả định lượng tử đều. Cộng hai cạnh đối diện rồi lấy trục xấu hơn. Không chia cho căn số lát vì các pixel có thể tương quan.
3. Cần ít nhất ba khung có chuẩn trực tiếp qua kiểm tra, thời gian tăng, ba vị trí tâm khác nhau và chênh lệch pha lấy mẫu tối thiểu 0,25 px trên một trục, tính theo khoảng cách tuần hoàn. Hai kích thước qua kiểm tra không được dao động quá 0,20 mm. Nếu không đủ, các trường hợp cần kiểm tra lặp chỉ trả hình chiếu.
4. Giữ `pixel_sensitivity_mm`, `profile_sensitivity_mm` ở hình học và danh sách `support_frames` khi dùng mô hình thay thế. `sensitivity_mm` là chỉ báo theo giả định đã chọn. Thử nhiều ngưỡng và nhiều khung không phát hiện được mọi sai lệch hệ thống, không tạo khoảng tin cậy hay chứng chỉ hiệu chuẩn. Đặt `sd_px` rõ ràng để chỉ dùng kiểm tra theo pixel.

### Đo một đoạn có tên

Dùng `features` để đo giữa hai mốc nhìn thấy trên cùng mặt. Ví dụ mô phỏng đo khoảng cách hai điểm trong khung số 0 bằng tọa độ trên ảnh gốc.

```json
{
  "features": {
    "0": [{"id": "AB", "a": [615.03, 552.92], "b": [780.94, 612.67]}]
  }
}
```

Chọn ID duy nhất trong từng khung, tránh hai tên dành cho hộp là `length` và `width`. Dùng cùng ID qua các góc nhìn để so sánh đúng một đoạn trên vật. Đầu mút nằm xa ngoài đường viền hơn 2 px sẽ bị bỏ qua để tránh gán nhầm vật. Khi có mặt tham chiếu, cả hai tọa độ đã chiếu được lưu ở `plane_endpoints_mm`. Nếu khoảng biến thiên của đoạn này vượt ngưỡng, bộ đo loại riêng ID đó. Mốc nhô cao cần dùng phép đo 3D bên dưới.

## Mốc nhô cao và góc kiểm tra

Ví dụ dưới đây minh họa định dạng tùy chọn cho ba khung mô phỏng. Thay các số bằng tọa độ và ma trận camera của nguồn đang đo. Mỗi khóa trong `tracks` là số thứ tự khung đã giải mã, bắt đầu từ 0. Mỗi ID phải theo đúng một điểm vật lý trong mọi góc nhìn.

```json
{
  "print_verified": true,
  "verified_static": true,
  "undistorted": true,
  "camera_matrix": [[2200, 0, 699.5], [0, 2200, 579.5], [0, 0, 1]],
  "sd_px": 0.25,
  "tracks": {
    "0": {"A": [652.88, 565.36], "B": [826.46, 627.91]},
    "1": {"A": [588.54, 533.12], "B": [751.54, 588.43]},
    "2": {"A": [615.39, 587.68], "B": [772.56, 642.32]}
  },
  "lengths": [["A", "B"]]
}
```

Giữ vật và bảng cố định tương đối với nhau, đổi góc máy, giữ nguyên tiêu cự và độ phân giải. Đầu vào phải được khử méo đúng một lần nếu dùng mô hình camera đã hiệu chuẩn. Không đặt `verified_static` cho vật đang chuyển động so với bảng. `moving` tắt phép đo 3D tĩnh.

Bộ đo cần ít nhất ba khung cùng độ phân giải có bảng đạt chuẩn và không cần hiệu chỉnh cục bộ. Các khung trước dùng để giao hội tia, với góc lớn nhất ít nhất 8°. Góc máy cuối cùng dùng để kiểm tra riêng, phải khác các hướng đã khớp ít nhất 3°. Bộ đo chỉ dùng bảng để đặt camera ở góc cuối. Tọa độ vật ở góc này không đi vào phép khớp 3D. `spatial.points_mm` dùng X và Y của bảng, Z âm về phía camera. `holdout_ray_mm` là khoảng cách vuông góc đến tia kiểm tra, không xác nhận độ sâu dọc tia đó.

`conditional_sd_mm` là độ nhạy tuyến tính theo nhiễu điểm ảnh giả định, có xét tác động chung của cùng một camera lên hai đầu đoạn đo. Nếu 1,96 lần độ lệch này vượt ngưỡng, kết quả chỉ còn giá trị tham khảo. Sai số bản in, lệch tâm ống kính, nhầm ID và sai số hệ thống có thể lớn hơn giá trị này. Thiếu ma trận camera thì bộ đo có thể thử giả thuyết pixel vuông và tâm ảnh ở giữa. Thiếu ID thì bộ đo thử lần theo chi tiết bên trong vật. Hai trường hợp này chỉ cho ước lượng. Không dùng khoảng cách xa nhất giữa hai điểm có họa tiết làm chiều dài toàn vật.

## Trục và góc nhìn thấy

`video_axes.axes(sample)` tìm các cặp cạnh dài gần song song trong vùng vật, sau đó ghép những hướng có đường kéo dài giao nhau gần đầu đoạn. Bộ dò bỏ các đoạn trùng với đường kẻ và ô mã đã đăng ký trên bảng. Khi không định vị được bảng và còn nhiều mã trong vùng cắt, bộ dò bỏ qua vùng này. Bóng đổ, vết sáng và các mép khác nhau trên cùng một thanh vẫn có thể tạo ra cặp giả.

- `scope` luôn là `image_only`. `status` là `hypothesis` khi có ít nhất một trục đề xuất, hoặc `insufficient` khi chưa đủ dấu vết.
- Mỗi phần tử `segments` lưu hai đầu trục `a`, `b` theo pixel ảnh gốc, chiều dài đoạn biểu diễn `length_px`, khoảng cách giữa hai đường cạnh `separation_px` và hai nhóm đoạn ảnh làm căn cứ trong `support_px`. `angle_deg` của trục tính từ chiều X dương sang chiều Y dương hướng xuống, trong khoảng từ 0° đến dưới 180°. `direction_difference_deg` là độ lệch hướng giữa hai cạnh.
- Mỗi phần tử `angles` tham chiếu hai chỉ số `i`, `j` bắt đầu từ 0 trong `segments`. `angle_deg` là góc nhỏ hơn giữa hai đường thẳng trên ảnh, từ 10° đến 90°. Không phân biệt được một góc và góc bù. `endpoint_gaps_px` ghi khoảng cách đến đầu gần nhất của mỗi trục. `intersection_px` là giao điểm toán học nếu nằm trong vùng vật. Nếu `outside_roi` là `true`, giá trị đó là `null`.

Giao điểm có thể lệch xa tâm đinh tán. Muốn xác nhận khớp quay, cần kiểm tra chuyển động tương đối qua nhiều trạng thái và quan sát tâm chốt riêng. Các giả thuyết trục không sinh kích thước theo mm.

## Thước và lập trình

Khi chưa có bảng hoặc thước đã khai báo, bộ dò thử tìm một hàng vạch tuần hoàn trên ảnh có cạnh dài tối đa 1.024 px. Kết quả `auto_ruler` chứa số khung, `ticks_px` đã đưa về ảnh gốc và khoảng cách trung vị `median_step_px`. Đây là giả thuyết về vị trí vạch. Răng cưa, vạch lặp hoặc chữ in có thể gây nhầm. Bộ dò không đọc chữ số, không suy ra đơn vị và không dùng hàng vạch này để đổi kích thước sang mm. Tắt bằng `auto_ruler: false`.

`rulers` là đối tượng có khóa là số thứ tự khung dưới dạng chuỗi. Mỗi giá trị dùng các trường `tick_mm`, `numbered_spans`, `ruler_roi` và `segments` theo [hướng dẫn thước](SCALE.md). Nếu chưa biết bước vạch, bỏ `tick_mm` và cung cấp hai khoảng đánh số rời nhau. Nếu đã biết bước vạch, vẫn cần một khoảng đánh số để kiểm tra. Dùng hai đầu khác cho đoạn cần đo.

Trong Python, `board(image, options)` nhận ảnh BGR kích thước gốc. `image_to_plane(calibration, points)` và `plane_to_image(calibration, points)` nhận mảng N × 2. Dùng cả hai hàm này khi `distortion` là `true`, vì `H` chỉ chứa phần biến đổi phối cảnh. `measure(samples, options)` nhận các khung của một lần xuất hiện với `frame`, `time_s`, `image`, `polygon`, `bbox` và `calibration`. Không dùng chung tùy chọn xác nhận cho các vật khác điều kiện đo.

## Kiểm thử

Chạy `python -B tests/verify_video_metric.py` bằng môi trường của dự án. Kiểm thử dùng ảnh dựng trong bộ nhớ. Với ba góc nhìn cách tâm bảng 585, 635 và 690 mm theo trục camera, đường viền 68 × 42 mm đã biết có sai số lớn nhất 0,0464 mm. Thử nghiệm này dùng tọa độ đường viền lý tưởng, nên không đánh giá khả năng tách nền.

Một đoạn dài 50 mm trên mặt cao 32 mm được kiểm tra với 48 lần thêm nhiễu độc lập 0,25 px vào từng tọa độ mốc. Cả 48 lần đều đạt điều kiện, phân vị 95 của sai số tuyệt đối là 0,1759 mm. Cả 48 lần cố ý dịch một mốc kiểm tra 7 px đều bị loại. Các lần thử dùng cùng ba góc máy mô phỏng và cùng bộ thông số camera đã biết. Cần đo đối chứng riêng trên vật thật và trên các cơ cấu đang chuyển động.

Kiểm thử hiệu chỉnh cục bộ dùng 64 bộ tọa độ mô phỏng cho mỗi điều kiện. Bảng dưới ghi trung bình sai số lớn nhất của từng bộ tại các mốc giữ riêng. Trường hợp nhiễu 0,4 px trên bảng phẳng có một lần hiệu chỉnh làm sai số tăng 0,03236 mm.

| Điều kiện | Chỉ biến đổi phối cảnh | Sau khi chọn mô hình | Số bộ có sai số tăng | Số bộ đạt chuẩn |
|---|---:|---:|---:|---:|
| Biến dạng trơn, nhiễu 0,1 px | 0,42772 mm | 0,17256 mm | 0 | 64 |
| Mặt phẳng, nhiễu 0,4 px | 0,32742 mm | 0,32792 mm | 1 | 61 |
| Mặt phẳng, nhiễu 1,25 px | 1,02310 mm | 1,02310 mm | 0 | 0 |

`python -B tests/verify_video_axes.py` kiểm tra 45 cặp thanh mô phỏng trên nền trơn. Sai số lớn nhất của góc trên ảnh là 0,0881°. Bốn cặp bổ sung có nền C01. Các trường hợp kiểm tra loại nhầm gồm ảnh trống, vòng tròn, hai thanh song song, hai thanh cắt nhau ở giữa, vùng nằm ngoài vật và bảng trống có hoặc không có dữ liệu hiệu chuẩn.

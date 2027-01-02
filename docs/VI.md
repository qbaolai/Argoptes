# Mình dùng Argoptes với AI như thế nào?

[Tải Argoptes RC.19 cho Windows 64-bit](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.19/Argoptes-1.0.0-rc.19-win-x64.zip) · [Ghi chú phát hành](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.19) · [Hướng dẫn cài đặt](#cài-trên-windows-64-bit)

[![Ba ảnh mô phỏng, tám tâm lỗ và hình minh họa mặt bích có đường kính vòng chia 88,003 mm](workflow/pitch-circle.png)](#chạy-thử-rc19)

Argoptes giúp bạn và AI kiểm tra từng kích thước ngay trên ảnh gốc. Trong [bài mẫu ba góc chụp](ring/example.json), phần mềm tìm được tám tâm và đề xuất đường kính vòng chia **88,003 mm**. Mặt bích, lỗ giữa và chiều dày là phần dựng minh họa.

**Chọn phiên bản** · [RC.19](#chạy-thử-rc19) để đo ảnh và trích khung hình · [Bản mã nguồn trên main](#kiểm-tra-video) để theo dõi và so sánh nhiều lần xuất hiện của một vật.

## Đo lần đầu bằng Studio

Giải nén trọn bộ, mở **Argoptes.exe** và bấm **VI** nếu giao diện đang dùng tiếng Anh. Để xem nhanh một báo cáo, chọn **Thử với 3 ảnh mẫu** ở [màn hình đầu](studio-start.png). Phần mềm đo một tấm có tám lỗ mô phỏng ngay trên máy, giữ nguyên dự án đang mở.

![Đặt tỉ lệ bằng bốn ô trên bảng và đo khe hở thước cặp](studio.png)

1. Chọn **Thêm ảnh → Đặt tỉ lệ**. Nếu chọn hai vạch 2 và 5 cm thì nhập **30 mm**. Với nhiều vạch cách đều, nhập khoảng cách giữa hai vạch liên tiếp.
2. Chọn **Độ dài**, bấm hai đầu cần đo. Lăn chuột để phóng to quanh con trỏ. Nhấn **Esc** để bỏ các điểm đang chọn. Khi cửa sổ hẹp, bấm **☰** để xem danh sách ảnh và số đo.
3. Chọn **So với số đo thực** nếu có số đo độc lập. Ví dụ trên dùng hai đầu mỏ đã khớp và đoạn chuẩn 96 mm, hiển thị **23,77 mm** so với **24,03 mm** trên màn hình thước. Có thể ghim độ lệch vào báo cáo. Số đối chiếu không thay đổi tỉ lệ.
4. **Xuất ảnh đo + JSON** lưu ảnh và tọa độ của ảnh hiện tại. **Báo cáo** cho xem cả dự án và xuất ZIP. Trước khi chia sẻ, kiểm tra ảnh gốc, đường dẫn và ghi chú trong gói.

Bản RC.19 đã qua 27 bài kiểm thử ngoài video, một bài kiểm tra video riêng và 250 ca mô phỏng biên lỗ bổ sung trên Windows. Chạy lại 10 ca ảnh thật cho cùng số đo và ảnh đánh dấu. [Chi tiết và giới hạn kiểm thử](RC19.md#test-record).

## Chạy thử RC.19

Trong thư mục đã giải nén, chạy lệnh sau bằng PowerShell để đo một tấm tám lỗ mô phỏng từ ba góc chụp.

```powershell
$r = .\Argoptes.exe pattern docs/ring/example.json | ConvertFrom-Json
Invoke-Item -LiteralPath $r.review
```

Bấm từng ảnh để xem tâm lỗ và đường tròn chia đề xuất. Vòng chia chuẩn trong bài thử có đường kính 88 mm. Đối với chi tiết thật, chỉ xác nhận cùng mặt phẳng khi **miệng lỗ ngang mặt chuẩn**. Bảng tám marker của ví dụ khác bảng C01. Khi không có bảng, có thể dùng các mốc XY đã đo hoặc đo dọc một cạnh thước có số. Ảnh đơn với thước đặt cạnh một vật nhô cao thường chưa đủ để bù chiều sâu.

[Hướng dẫn và giới hạn từng phép thử](RC19.md) · [Thước có vạch](SCALE.md) · [Đo với khung chuẩn 3D](RIG.md)

## Kiểm tra video

Để chạy Studio từ nhánh `main`, mở PowerShell tại thư mục mã nguồn trên Windows có Python 3.11 và Tk.

~~~powershell
py -3.11 -m venv .venv
$python = ".venv/Scripts/python.exe"
& $python -m pip install -r requirements.txt
& $python src/app.py --desktop
~~~

1. Chọn **Video → Phân tích video và ảnh… → Chọn video…** rồi mở đoạn quay và bấm **Phân tích**. Mốc chuẩn cần nằm trên cùng mặt phẳng với phần cần đo.
2. Trong báo cáo, chọn một phép đo. Chuyển qua lại giữa **Ảnh gốc** và **Đường đo** để kiểm tra hai đầu mút.
3. Kiểm tra xem phần mềm có ghép đúng vật qua các lần xuất hiện không. Lưu các chỉnh sửa thành phiên bản mới. Muốn đối chiếu hai lần quay, chọn **So báo cáo…** và mở hai tệp `evidence.json`.

[![Báo cáo đang mở khung 15 của vật thứ hai, kèm đường đo và các khung lân cận](workflow/video-review.png)](workflow/video-review.png)

Trong [video mô phỏng này](https://github.com/qbaolai/Argoptes/blob/afdcf5c1ba51e6e22034b81e9262d725f9db1059/tests/verify_twin_compare.py#L102-L109), chiều dài bao của cùng một vật thay đổi từ **75,03 mm** lên **87,04 mm**. Vật rời khỏi khung hình giữa hai lần đo. Chênh lệch **12,01 mm** chưa đủ để xác định hành trình liên tục hay giới hạn của khớp.

[Xem cách quay, kết quả thử nghiệm và giới hạn](VIDEO.md) · [Kiểm tra chuyển động](VIDEO_MOTION.md) · [Điều kiện đo trên mặt phẳng](VIDEO_METRIC.md)

## Từ ảnh bút chì thợ mộc đến mô hình SolidCraft

![Mô hình R2 của bút NicPro CP5000 và bao cài](cp5000/Preview.png)

| Bút | Ống dẫn kim loại | Bao cài |
|---|---|---|
| ![Đo chiều dài bút](cp5000/pencil.jpg) | ![Đo ống dẫn](cp5000/guide.jpg) | ![Đo bao cài](cp5000/holster.jpg) |
| Ảnh 158,25 mm · CAD 157 mm | Ảnh 38,53 mm · CAD 40 mm | Ảnh 117,80 mm · CAD 109 mm |

Đường xanh đánh dấu đoạn đo, đường vàng là mốc 24 mm. Chiều dài bao cài trên ảnh lớn hơn mô hình **8,80 mm**. Các chi tiết nằm cao hơn mặt giấy. Kích thước CAD là giá trị chọn khi dựng hình, chưa được đo đối chứng trên vật thật.

[Bảng tám phép đo](cp5000/ledger.csv) · [Ảnh trình chỉnh kích thước song ngữ](cp5000/Editor.png) · [Quy trình SolidCraft](../workflow/argoptes/SOLIDCRAFT.md)

## Tự kiểm tra phép đo trên ảnh thật

### Chai thuốc nhỏ mắt · đo được gì khi chỉ có thước?

<a href="rc19/ruler-2.jpg"><img src="rc19/ruler-2.jpg" width="35%" alt="Ảnh 2 với thước nằm ngang và đoạn đo 10,026 mm"></a>
<a href="rc19/ruler-3.jpg"><img src="rc19/ruler-3.jpg" width="62%" alt="Ảnh 3 với thước dọc và đoạn đo 9,994 mm"></a>

Bấm vào từng ảnh để xem các vạch mà Argoptes nhận diện. Mình đọc số trên thước rồi đánh dấu hai đoạn 20 mm riêng biệt, màu xanh lá. Phần mềm dùng đoạn đầu để suy ra bước vạch **0,5 mm**, dùng đoạn thứ hai để kiểm tra, rồi đo một đoạn khác màu xanh ngọc.

| Ảnh | Số vạch | Đoạn kiểm tra 20 mm | Đoạn cần đo 10 mm |
|---|---:|---:|---:|
| 2 · thước ngang | 202 | 20,058 mm | 10,026 mm |
| 3 · thước dọc | 199 | 20,027 mm | 9,994 mm |

Hai kết quả này trùng với lần đo trên RC.11. Điểm mới là cả bốn lần cố ý nhập sai bước vạch đều không trả kích thước cho AI. Một lần dừng trước khi tạo báo cáo. Các đoạn cùng nằm trên một cây thước nên chưa kiểm chứng được độ chính xác của bản thân thước.

**Đường kính chai vẫn chưa xác định được.** Dải số trên [ảnh 2](rc19/bottle-2.jpg) và [ảnh 3](rc19/bottle-3.jpg) cho thấy kết quả thay đổi thế nào khi giả định các tiêu cự khác nhau. Thử lại trên RC.19 cho cùng kết quả như trước. Để kiểm chứng, có thể đo trực tiếp bằng thước cặp hoặc chụp lại với [mốc chuẩn ở nhiều độ cao](RC19.md#rc17--known-height-step-without-exif) nếu đáp ứng điều kiện đặt chai.

[Cách chọn vạch và kiểm tra tỉ lệ](SCALE.md) · [Ảnh đo trên RC.11](ruler-p2.jpg)

<details>
<summary>So sánh với các bản trước</summary>

Từ RC.10 đến RC.11, sai lệch tuyệt đối trung bình trên [15 đoạn danh định 10 mm](ruler-comparison.csv) giảm từ 0,0486 xuống 0,0183 mm. Khi thử các tiêu cự giả định, chênh lệch trung bình giữa hai ảnh về đường kính chai tăng từ 0,0287 lên 0,0351 mm. [Dữ liệu RC.10](bottle.csv).

</details>

### Thước cặp · vì sao đo vạch tốt hơn mà đo khe lại kém đi?

| Lấy chuẩn từ bốn ô 24 mm | Lấy chuẩn từ bốn đoạn trên thân thước |
|---|---|
| ![Ảnh 13 với đường chuẩn trên giấy và hai điểm đo ở mỏ thước](rc19/jaws-board.jpg) | ![Ảnh 13 với các đoạn chuẩn trên thân và cùng hai điểm đo](rc19/jaws-rail.jpg) |
| **23,767 mm** · thấp hơn 0,263 mm | **23,704 mm** · thấp hơn 0,326 mm |

Màn hình hiện **24,03 mm**. Hai cách trên dùng cùng hai mép mỏ thước và đều cần xem lại. Lần chọn điểm thủ công trước đây thấp hơn 0,20 mm. Khi dùng toàn bộ bảng để hiệu chuẩn, phần mềm từ chối kết quả vì sai lệch kiểm tra là 3,30 pixel.

Trong một thử nghiệm riêng, mình dùng bảy vạch để hiệu chuẩn và để dành sáu vạch để kiểm tra. So với mô hình tuyến tính, hiệu chỉnh phối cảnh làm sai lệch tuyệt đối trung bình **dọc thân thước** giảm từ 0,040 xuống 0,013 mm. Khi áp dụng cho khe mỏ, kết quả lại giảm từ 23,594 xuống 23,530 mm, xa số hiển thị hơn. Hai điểm đo cách đường chuẩn khoảng 222 pixel và một điểm còn nằm ngoài đoạn hiệu chuẩn khi chiếu lên đường này.

[Bảng kết quả RC.19](rc19/measurements.csv) dùng tọa độ pixel trên ảnh gốc. Ảnh trên trang đã thu nhỏ. Số chữ số sau dấu phẩy giúp so sánh các lần tính, không thể hiện độ chính xác vật lý. Xem thêm [ảnh đo cũ](jaw.png), [thống kê khớp biên](jaw.csv) và [giới hạn kiểm thử](RC19.md#test-record).

### Con lăn

Dùng hai vạch 70 và 200 mm trên thân làm chuẩn, đường kính con lăn ước tính **11,14 mm**. Chưa đo đối chứng bằng dụng cụ khác.

![Đường kính con lăn](roller.png)

[Xem cách xuất ảnh và CSV](GUIDE.md#measure).

Bạn thử với hình này trước nhé. Mình để sẵn trong thư mục `docs` để bạn khỏi phải đi kiếm thước rồi chụp hình ngay từ đầu.

![Tấm mẫu có ba lỗ](plate.png)

## Cài trên Windows 64-bit

1. Vào [Releases](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.19), tải file có đuôi **win-x64.zip**. Giải nén cả thư mục vào chỗ bạn định dùng lâu dài. Mở `Argoptes.exe` là dùng được Studio.
2. Nếu dùng Codex, cài Python 3.11 trở lên. Mở thư mục chứa file exe, gõ `powershell` trên thanh địa chỉ rồi nhấn Enter.
3. Chạy dòng đầu để xem chương trình sẽ thêm gì. Nếu đúng thư mục của bạn thì chạy dòng thứ hai.

~~~powershell
python tools/setup_agent.py
python tools/setup_agent.py --install
~~~

Nếu đã có skill hoặc máy chủ Argoptes, trình cài đặt sẽ dừng và giữ nguyên cấu hình. Kiểm tra đường dẫn tới bản đang dùng trước khi cập nhật.

Sau khi cài đặt, tắt rồi mở lại Codex. Mở thư mục vừa giải nén trong Codex và thử nhắn như vầy.

> Đọc AGENTS.md và skill Argoptes giùm mình. Dùng Argoptes xem hình docs/plate.png, đo thử đường kính lỗ ở giữa. Cho mình xem luôn hình bắt biên và giải thích lấy tỉ lệ ở đâu ra nhé.

![Biên lỗ giữa](edge.png)

Bạn sẽ thấy một vòng tròn như hình trên. Từ vạch 0 tới 50 mm là 320 pixel. Lỗ rộng khoảng 98 pixel, tính ra khoảng **15,3 mm**. Nếu AI nói luôn lỗ sâu bao nhiêu thì hỏi lại coi nó lấy số đó ở đâu ra nhé. Hình này chưa có thông tin chiều sâu.

## Giờ tới chi tiết của bạn

Chụp thẳng mặt cần đo. Nhớ kê thước ngang với mặt đó. Ví dụ bạn đo mặt trên của một cái hộp mà lại để thước dưới bàn thì dễ bị sai tỉ lệ. Chụp thêm mặt bên nếu cần chiều cao. Chừa một kích thước đo bằng thước cặp để kiểm tra sau.

> Hình mình để trong D:\Parts. Xem đủ các góc trước, đánh dấu giúp mình từng vị trí đo. Lập bảng kích thước theo mm, ghi rõ số nào đo được, số nào đang đoán. Thiếu góc nào thì chỉ mình chụp thêm. Khoan dựng CAD.

## Nếu AI chưa thấy Argoptes

Chạy `python workflow/argoptes/scripts/check.py doctor` trong thư mục chứa file exe. Nếu báo đã có cấu hình, kiểm tra đường dẫn cũ trước khi sửa. Với AI khác có hỗ trợ MCP stdio, dùng đường dẫn đầy đủ tới file exe và đối số `--mcp`. Cho AI đọc [skill](../workflow/argoptes/SKILL.md). Nếu AI chỉ chat trên web và không truy cập được máy, bạn có thể [chạy bằng PowerShell](GUIDE.md#first-run) rồi gửi ảnh kết quả đã kiểm tra thông tin riêng tư.

[Đối chiếu với thước cặp](G01.md) · [Hướng dẫn chi tiết](GUIDE.md)

## Giấy phép

Mình phát hành Argoptes theo [GNU GPL phiên bản 3](../LICENSE) (GPL-3.0-only). Bạn có thể tải [mã nguồn đi kèm bản Windows](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.19/Argoptes-1.0.0-rc.19-source.zip) và [tự build](RELEASE.md).

## Donate for me

Nếu Argoptes giúp bạn đỡ mất vài tiếng ngồi vẽ lại chi tiết thì bạn có thể mời mình một ly cà phê qua PayPal nhé. Cảm ơn bạn!

**PayPal** · `laiquocbao222@gmail.com`

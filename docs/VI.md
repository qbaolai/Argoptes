# Mình dùng Argoptes với AI như thế nào?

## Chạy thử RC.19

Trong thư mục đã giải nén, chạy lệnh sau bằng PowerShell để đo một tấm tám lỗ mô phỏng từ ba góc chụp.

```powershell
$r = .\Argoptes.exe pattern docs/ring/example.json | ConvertFrom-Json
Invoke-Item -LiteralPath $r.review
```

Bấm từng ảnh để xem tâm lỗ và đường tròn chia đề xuất. Vòng chia chuẩn trong bài thử có đường kính 88 mm. Đối với chi tiết thật, chỉ xác nhận cùng mặt phẳng khi **miệng lỗ ngang mặt chuẩn**. Bảng tám marker của ví dụ khác bảng C01. Khi không có bảng, có thể dùng các mốc XY đã đo hoặc đo dọc một cạnh thước có số. Ảnh đơn với thước đặt cạnh một vật nhô cao thường chưa đủ để bù chiều sâu.

[Hướng dẫn và giới hạn từng phép thử](RC19.md) · [Thước có vạch](SCALE.md) · [Đo với khung chuẩn 3D](RIG.md)

## Từ ảnh bút chì thợ mộc đến mô hình SolidCraft

![Mô hình R2 của bút NicPro CP5000 và bao cài](cp5000/Preview.png)

| Bút | Ống dẫn kim loại | Bao cài |
|---|---|---|
| ![Đo chiều dài bút](cp5000/pencil.jpg) | ![Đo ống dẫn](cp5000/guide.jpg) | ![Đo bao cài](cp5000/holster.jpg) |
| Ảnh 158,25 mm · CAD 157 mm | Ảnh 38,53 mm · CAD 40 mm | Ảnh 117,80 mm · CAD 109 mm |

Đường xanh đánh dấu đoạn đo, đường vàng là mốc 24 mm. Chiều dài bao cài trên ảnh lớn hơn mô hình **8,80 mm**. Các chi tiết nằm cao hơn mặt giấy. Kích thước CAD là giá trị chọn khi dựng hình, chưa được đo đối chứng trên vật thật.

[Bảng tám phép đo](cp5000/ledger.csv) · [Ảnh trình chỉnh kích thước song ngữ](cp5000/Editor.png) · [Quy trình SolidCraft](../workflow/argoptes/SOLIDCRAFT.md)

## Tự kiểm tra phép đo

### Mỏ thước cặp

![Mỏ thước cặp và điểm đo](jaw.png)

Màn hình hiện **24,03 mm**. Phần mềm dùng bốn ô 24 mm làm chuẩn và đo được **23,77 mm**, thấp hơn 0,26 mm. Lần chọn điểm thủ công trước đó lệch 0,20 mm. Mỏ thước nằm cao hơn mặt giấy. [Xem tọa độ và sai số khớp](jaw.csv).

### Chai thuốc nhỏ mắt chỉ có thước làm chuẩn

![Vạch thước và lỗ tròn được nhận diện cạnh chai thuốc](ruler-p2.jpg)

RC.11 nhận diện được **199 vạch** trong ảnh này. Trên 15 đoạn danh định 10 mm ở hai ảnh, sai lệch tuyệt đối trung bình giảm từ 0,0486 xuống 0,0183 mm. Khi quét các tiêu cự giả định, độ chênh trung bình giữa hai kết quả đo đường kính chai tăng từ 0,0287 lên 0,0351 mm. Dải trên hình giả định máy chụp từ trên xuống. Chưa có số đo đối chứng độc lập.

[So sánh 15 đoạn](ruler-comparison.csv) · [Dữ liệu RC.10](bottle.csv)

### Con lăn

Dùng hai vạch 70 và 200 mm trên thân làm chuẩn, đường kính con lăn ước tính **11,14 mm**. Chưa đo đối chứng bằng dụng cụ khác.

![Đường kính con lăn](roller.png)

[Xem cách xuất ảnh và CSV](GUIDE.md#measure).

Bạn thử với hình này trước nhé. Mình để sẵn trong thư mục `docs` để bạn khỏi phải đi kiếm thước rồi chụp hình ngay từ đầu.

![Tấm mẫu có ba lỗ](plate.png)

## Cài trên Windows 64-bit

1. Vào [Releases](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.11), tải file có đuôi **win-x64.zip**. Giải nén cả thư mục vào chỗ bạn định dùng lâu dài. Mở `Argoptes.exe` là dùng được Studio.
2. Nếu dùng Codex, cài Python 3.11 trở lên. Mở thư mục chứa file exe, gõ `powershell` trên thanh địa chỉ rồi nhấn Enter.
3. Chạy dòng đầu để xem chương trình sẽ thêm gì. Nếu đúng thư mục của bạn thì chạy dòng thứ hai.

~~~powershell
python tools/setup_agent.py
python tools/setup_agent.py --install
~~~

Tắt rồi mở lại Codex. Mở thư mục vừa giải nén trong Codex và thử nhắn như vầy.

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

Mình phát hành Argoptes theo [GNU GPL phiên bản 3](../LICENSE) (GPL-3.0-only). Bạn có thể tải [mã nguồn đi kèm bản Windows](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.11/Argoptes-1.0.0-rc.11-source.zip) và [tự build](RELEASE.md).

## Donate for me

Nếu Argoptes giúp bạn đỡ mất vài tiếng ngồi vẽ lại chi tiết thì bạn có thể mời mình một ly cà phê qua PayPal nhé. Cảm ơn bạn!

**PayPal** · `laiquocbao222@gmail.com`

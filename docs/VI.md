**Bản thử nghiệm cục bộ RC.9** · Xem [hướng dẫn](GUIDE.md#rc6rc9-validation-candidate). Liên kết tải công khai dưới đây dành cho RC.5. Phép đo mỏ thước sau tinh chỉnh lệch 0,26 mm so với màn hình, tăng từ 0,20 mm. Chưa đạt điều kiện Stable.

# Mình dùng Argoptes với AI như thế nào?

## Tự kiểm tra phép đo

Màn hình hiện **24,03 mm**. Bốn ô 24 mm trên giấy trải dài 427 pixel. Khoảng mở 106 pixel tương ứng **23,83 mm**, thấp hơn số hiển thị khoảng 0,20 mm. Mỏ thước cao hơn mặt giấy. Góc chụp và cách chọn điểm cũng ảnh hưởng kết quả.

![Mốc vàng và khoảng mở màu xanh](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.5/gap-measure.png)

Dùng hai vạch 70 và 200 mm trên thân làm chuẩn, đường kính con lăn ước tính **11,14 mm**. Chưa đo đối chứng con lăn bằng dụng cụ khác.

![Đường kính con lăn](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.5/wheel-measure.png)

[Xem cách xuất ảnh và CSV](GUIDE.md#measure).

Bạn thử với hình này trước nhé. Mình để sẵn trong thư mục `docs` để bạn khỏi phải đi kiếm thước rồi chụp hình ngay từ đầu.

![Tấm mẫu có ba lỗ](plate.png)

## Cài trên Windows 64-bit

1. Vào [Releases](https://github.com/qbaolai/Argoptes/releases/tag/v1.0.0-rc.5), tải file có đuôi **win-x64.zip**. Giải nén cả thư mục vào chỗ bạn định dùng lâu dài. Mở `Argoptes.exe` là dùng được Studio.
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

Mình phát hành Argoptes theo [GNU GPL phiên bản 3](../LICENSE) (GPL-3.0-only). Bạn có thể tải [mã nguồn đi kèm bản Windows](https://github.com/qbaolai/Argoptes/releases/download/v1.0.0-rc.5/Argoptes-1.0.0-rc.5-source.zip) và [tự build](RELEASE.md).

## Donate for me

Nếu Argoptes giúp bạn đỡ mất vài tiếng ngồi vẽ lại chi tiết thì bạn có thể mời mình một ly cà phê qua PayPal nhé. Cảm ơn bạn!

**PayPal** · `laiquocbao222@gmail.com`

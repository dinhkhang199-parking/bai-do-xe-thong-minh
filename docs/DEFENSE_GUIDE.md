# Kịch bản bảo vệ đồ án phần mềm

## Phạm vi và đóng góp

ITS hỗ trợ nhân viên quản lý xe vào/ra, nhận dạng từ ảnh, đối chiếu vé, tính phí và audit. Phần cứng được mô phỏng theo phạm vi người dùng xác nhận. Không phải hệ thống tự lái/barrier tự trị; OCR cần người xác nhận. Phân biệt phần tự thiết kế nghiệp vụ/tích hợp/kiểm thử với thư viện, pretrained weights, dịch vụ vision và mã được AI hỗ trợ. Mỗi thành viên điền đóng góp thật và tự giải thích source.

## Demo 5 phút cho người trực làn

**Chuẩn bị trước buổi trình bày.** Giải nén toàn bộ bản bàn giao vào một thư mục mới trên Windows x64. Mở PowerShell tại thư mục chứa README. Cài Python 3.14 x64 rồi chạy:

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements/windows-py314.lock.txt
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe scripts/serve.py --demo --demo-dir work/demo-5-phut --open-browser
```

Nếu dùng Python qua uv, có thể dùng đường dẫn tuyệt đối đến Python 3.14 thay cho `py -3.14`. Mặc định demo mở ở `http://127.0.0.1:8001`. Để diễn tập lại với dữ liệu trắng, chọn tên thư mục demo mới. Mật khẩu demo cho từng vai trò nằm trong [README](../README.md#hai-cách-mở-app). Đăng nhập **admin**, mở **Biểu phí**, chọn **Xe máy → Theo lượt**, đặt **3.000 đồng**, miễn phí **0 phút**, bật áp dụng rồi lưu. Đăng xuất, vào lại bằng **operator**. Chuẩn bị hai [ảnh biển giả lập](demo-5-phut). Hai ảnh dùng chữ in rõ để nhập biển bằng tay.

| Thời gian | Người trình bày thực hiện | Người xem kiểm tra |
|---|---|---|
| 0:00–1:00 | Vào **Xe vào**, chọn V1, tải ảnh 59-B1 345.71, nhập biển đúng ảnh và mã thẻ giả `00AB71`. Xác nhận. | Vé ở `IN_PARKING`, khu A còn 0/1 chỗ. |
| 1:00–2:00 | Chọn V2, dùng ảnh 59-B1 345.72 và để trống ô thẻ để xin vé QR. Sau cảnh báo khu đầy, đổi sang V3 rồi gửi lại. | V1 và V2 dùng chung một chỗ. Lần bị chặn giữ ảnh và chỉ báo lỗi khu đầy. Lần gửi qua V3 cấp một vé QR ở khu B. |
| 2:00–3:00 | Sang **Xe ra**, tra lại thẻ giả của xe đầu, tải ảnh .71, nhập đúng biển và xác nhận đối chiếu. | Hai ảnh thuộc cùng lượt. Vé ở `EXIT_APPROVED`, cần thu 3.000 đồng. |
| 3:00–4:00 | Nhấn **Thu tiền**, chọn tiền mặt, nhập **10.000**, xem tiền thừa, đánh dấu xác nhận và ghi thu. | Có một mã phiếu, tiền thừa 7.000 đồng. Xe chưa rời bãi, thẻ vẫn bận. |
| 4:00–5:00 | Khi giả lập xe đã qua, nhấn **Xác nhận xe đã ra**. Xem giờ ra và mở lại Xe vào để kiểm tra khu A. | Vé `COMPLETED`, khu A còn 1/1. Thẻ vừa trả có thể dùng cho lượt kế tiếp. Vé QR ở khu B vẫn mở. |

Nếu được hỏi về mất thẻ, dùng một lượt RFID mới. Tại **Xe ra → Báo mất thẻ RFID**, ghi biển, làn và thông tin tiếp nhận. **Admin → Cần kiểm tra** mở hồ sơ, ghi căn cứ, từ chối hoặc cấp thẻ thay thế rảnh. Quyết định duyệt giữ nguyên mã vé và khóa mã thẻ cũ. Khi quét nhầm, dùng **Xóa thẻ vừa quét và tìm vé khác**.

## Demo 10–12 phút

1. `start_demo.bat`: chỉ ra nhãn Demo ngoại tuyến, cổng 8001 và DB riêng. Đăng nhập admin; giải thích dữ liệu rỗng là thật. Demo có thể nhập tay khi không có mạng.
2. Bật một biểu phí demo, mô tả vì sao biểu phí mặc định chưa dùng thu tiền và snapshot được lưu lúc vào.
3. Đăng nhập operator. Chọn ảnh thử; nhập biển đầy đủ, xác nhận vào, xem vé/QR. Gửi trùng biển: hệ thống chặn.
4. Cho xe ra sai một ký tự, chỉ ra NEEDS_REVIEW và thanh toán chưa được phép. Duyệt có lý do để chuyển sang EXIT_APPROVED. Sau khi ghi thu, bảo vệ xác nhận xe qua để hoàn tất lượt.
5. Thu tiền mặt trong DB demo; thử gửi lại yêu cầu: receipt giữ nguyên. Đổi biểu phí, giải thích vé cũ vẫn có snapshot cũ.
6. Đăng nhập viewer; chỉ xem. Nêu rằng API kiểm quyền độc lập với việc giấu nút.
7. Mở báo cáo test/coverage/source manifest và ma trận yêu cầu; diễn giải một test race.
8. Chuyển bản cấu hình thật bằng `start.bat` ở 8000 để demo OCR khi đã chuẩn bị provider. Nếu provider mất kết nối, dùng đối chiếu/nhập tay và nói rõ OCR thật chưa chạy trong demo ngoại tuyến.
9. Trình bày kết quả field evaluation nếu đã có nhãn độc lập; nếu chưa có, nêu đúng giới hạn và công cụ đo đã hoàn thành. Không gọi 12 ca chẩn đoán là độ chính xác toàn bộ bãi.

Không thử giao dịch MB thật hoặc thay phiên ngân hàng trong buổi demo bất ngờ. Dùng hồi quy provider giả để giải thích thuật toán đối soát.

## Câu hỏi cốt lõi và hướng chứng minh

**Diễn tập đổi ca khi xe đã trả tiền.** Trong demo ngoại tuyến, cấu hình phí theo lượt 3.000đ. Dùng tài khoản `operator` mở **Bàn giao ca** với 50.000đ tiền đầu ca. Cho xe vào, đối chiếu xe ra, thu 10.000đ và trả lại 7.000đ. Lúc xe còn ở bãi, chốt ca với 53.000đ. Đăng nhập bằng tài khoản demo thứ hai có quyền ghi, đếm và nhận 53.000đ, mở vé trong danh sách **Đã thu tiền · Chờ xe ra**. Khi quan sát xe qua, bấm **Xác nhận xe đã ra**. Kiểm tra biên bản ca đầu có một phiếu 3.000đ, ca tiếp theo có một lượt ra. Có thể trình bày vào giờ bất kỳ. [Sơ đồ BPMN của tình huống](phan-tich-nghiep-vu/FR03-ban-giao-ca.bpmn)

| Câu hỏi | Source/bằng chứng để tự trình bày |
|---|---|
| Hai cổng gửi cùng biển thì sao? | `BEGIN IMMEDIATE`; test 48 lần vào/36 lần ra đồng thời |
| Vì sao không sửa B thành 8 khi đối chiếu? | Phân biệt candidate OCR với định danh vé; test identity và benchmark integrity |
| OCR đúng format có chắc đúng xe không? | Không; ảnh nhiều biển, uncertainty, disagreement và human confirmation |
| Phản hồi đến sau khi đổi ảnh/tài khoản? | Scan token hash/owner và frontend request guards |
| Đổi phí có làm sai vé cũ? | `ticket_billing.policy_json` chụp tại entry; quote có hash |
| Giao dịch được đọc hai lần có thu hai lần? | Unique receipt/ticket và bank_reference theo account; transaction |
| Tại sao SQLite? | Đơn máy và tải đồ án; transaction đơn giản. Nhiều máy/làn cần kiểm thử tải và thiết kế DB phù hợp |
| Tại sao API và SPA? | Phân tách HTTP/UX khỏi nghiệp vụ; tránh nhân bản quy tắc ở UI |
| OCR accuracy đo thế nào? | Nhãn người kiểm độc lập, nhóm không rò split, hash ảnh, exact identity, false accept, abstain, P95 |
| Coverage 75% nói gì? | Mã đã chạy trong test, không phải chứng minh không có bug hay chất lượng nhãn |
| Những gì chưa có? | Phần cứng thật ngoài phạm vi; CI remote, field validation và đóng góp cá nhân chỉ ghi khi có chứng cứ |

## Bài tập bảo vệ cá nhân

Tự giải thích và thực hiện một thay đổi nhỏ (ví dụ sửa khoảng miễn phí, thêm filter nhật ký) trong checkout tạm; viết test đúng nghiệp vụ, chạy test và giải thích diff. Không học thuộc điểm số. Rubric giảng viên và phần trả lời trực tiếp quyết định điểm học phần.

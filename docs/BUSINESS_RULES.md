# Business Rules - ITS Smart Parking ALPR

## Ticket lifecycle

```txt
IN_PARKING -> NEEDS_REVIEW
IN_PARKING -> CANCELLED
NEEDS_REVIEW -> IN_PARKING (đối chiếu lại lần ra đã bị từ chối, giữ nguyên thẻ và vé)
NEEDS_REVIEW -> CANCELLED
IN_PARKING / NEEDS_REVIEW -> EXIT_APPROVED (đã duyệt đối chiếu)
EXIT_APPROVED -> COMPLETED (bảo vệ xác nhận xe đã qua; vé có biểu phí cần phiếu thu)
```

## Entry rules

- Mỗi biển số chỉ được có một ticket đang mở.
- Ticket đang mở gồm `IN_PARKING`, `NEEDS_REVIEW` và `EXIT_APPROVED`. Một mã thẻ chỉ được gắn với một lượt mở. Vé RFID cần biểu phí đang bật cho loại xe lúc cấp.
- Biển số phải được chuẩn hóa theo format biển số Việt Nam.
- Nếu OCR confidence thấp mà operator không nhập tay, ticket vẫn được tạo nhưng đánh dấu `review_required`.

## Exit rules

- Chỉ ticket `IN_PARKING` mới được checkout.
- Khi biển khớp và không còn cảnh báo, cả vé QR và vé RFID chuyển `EXIT_APPROVED` và vẫn chiếm chỗ. Vé RFID yêu cầu quét đúng thẻ.
- Nếu biển số xe ra không khớp: `NEEDS_REVIEW` và `MISMATCH`.
- Ticket `NEEDS_REVIEW` phải được operator/admin xử lý trước khi coi là hoàn tất.

## Review rules

- `APPROVE_EXIT` chấp thuận ngoại lệ. `MARK_MATCH` xác nhận biển khớp sau khi đối chiếu. Cả hai yêu cầu ghi căn cứ và chốt phí lúc duyệt. Cả hai loại vé chuyển `EXIT_APPROVED`. Vé có biểu phí đã lưu lúc vào cần phiếu thu (kể cả mức 0 đồng). Vé QR không áp dụng biểu phí vẫn cần xác nhận xe đã ra để chuyển `COMPLETED`.
- Lần đối chiếu đầu, lần duyệt và lúc xe qua có mốc giờ riêng. Báo phí cũ dùng giờ ra đã lưu, phiếu đã thu giữ nguyên số tiền và giờ chốt trên chứng từ.
- `REJECT_EXIT`: giữ ticket ở `NEEDS_REVIEW` để tiếp tục xử lý.
- Sau một lần từ chối, operator hoặc admin có thể chọn **Cho đối chiếu lại tại làn** và ghi lý do. Hệ thống lưu lần bị từ chối và mở lại chính lượt gửi. Trạm ra phải thu một ảnh mới, đối chiếu lại và quét đúng thẻ với vé RFID. Sự kiện `EXIT_REOPENED` có `attempt_id`; người được phép xem ảnh có thể tra ảnh cũ qua `GET /tickets/{ticket_id}/images/exit?attempt={attempt_id}`.
- Báo cáo ngày tính lượt vào theo giờ vào, lượt ra mới theo thời điểm xác nhận xe qua (UTC+7). Vé QR đã hoàn tất và chưa có thời điểm qua cổng dùng giờ ra đã lưu. Lượt đang chờ duyệt hoặc đang chờ xe qua không tăng số xe ra.

## Quy trình giả lập trong demo ngoại tuyến

- **Bàn giao ca** mô phỏng một quỹ dùng chung. Từ khi mở ca đầu tiên, tài khoản giữ quỹ ghi các phiếu thu thủ công và xác nhận xe qua. Tiền dự kiến bằng tiền đầu ca cộng phí tiền mặt thực thu. Chuyển khoản thủ công được thống kê riêng. Khi chốt, lưu số đếm thực tế, lý do nếu lệch và danh sách các vé đã thu đang chờ ra. Người kế tiếp đối chiếu số đã đếm với biên bản giao hoặc kết quả kiểm quỹ đã duyệt, rồi xác nhận bằng tài khoản của mình.
- Phiếu thuộc ca ghi thu, lượt ra thuộc ca quan sát xe qua. Đổi ca giữ nguyên vé, chỗ, thẻ và mức phí. Vé ghi nhận trước lần mở quỹ đầu tiên vẫn tra được theo phiếu gốc. Demo chưa mô hình hóa nộp bớt tiền khỏi quỹ hoặc phụ thu do chậm qua cổng.

- Ở **Xe vào**, bảo vệ chọn làn đã gán khu. V1 và V2 dùng chung một chỗ của khu A, V3 dùng tám chỗ của khu B, V4 thuộc khu C tạm đóng. Yêu cầu cũ không gửi làn sử dụng V3. Máy chủ kiểm tra và giữ chỗ trong cùng giao dịch tạo vé. Chỗ được trả khi xe qua hoặc khi quản trị viên hủy hợp lệ một vé lập sai. Vé cũ thiếu làn vẫn giữ nguyên và không được tự gán khu.
- Ở **Xe ra → Báo mất thẻ RFID**, bảo vệ nhập biển, làn ra và thông tin tiếp nhận giả lập. Hệ thống ghi giờ, người lập và lượt RFID khớp nếu tìm thấy. Vé liên quan tiếp tục chiếm chỗ. Trong lúc hồ sơ mở, hệ thống chặn đối chiếu ra, hủy vé và xác nhận xe qua.
- Ở **Cần kiểm tra → Hồ sơ mất thẻ RFID**, quản trị viên ghi căn cứ và từ chối hoặc duyệt cấp lại. Từ chối giữ hiệu lực thẻ cũ. Duyệt yêu cầu đúng vé và một mã thay thế còn rảnh. Trong cùng giao dịch, hệ thống khóa mã cũ cho các lượt sau và gắn mã thay thế vào vé gốc. Bảo vệ tiếp tục quy trình bình thường theo trạng thái hiện tại của vé. Nhật ký giữ giờ, người quyết định và mã hồ sơ. Các giá trị sức chứa, vai trò và cách xử lý thẻ nêu trên là giả định của demo.
- Báo cáo dùng ngày địa phương UTC+7 của từng lần đối chiếu để đếm lệch biển, yêu cầu kiểm tra và lần nhập tay. Trường hợp có nhật ký giữ được cả lần bị từ chối và lần làm lại. Vé lịch sử thiếu nhật ký dùng các mốc còn lưu trên vé.

## Cancel rules

- Chỉ `admin` được hủy ticket.
- Có thể hủy ở `IN_PARKING` và `NEEDS_REVIEW`. Lượt RFID đã duyệt chỉ đóng sau khi có phiếu thu và xác nhận xe qua.
- Hủy ticket bắt buộc có lý do.

## Role permissions

| Action | admin | operator | viewer |
|---|---:|---:|---:|
| View logs/tickets/events | yes | yes | yes |
| Vehicle entry/exit | yes | yes | no |
| Resolve review | yes | yes | no |
| Cancel ticket | yes | no | no |
| View audit logs | yes | no | no |

## Audit and event logging

- `parking_logs`: lưu trạng thái hiện tại của ticket.
- `parking_events`: lưu event nghiệp vụ xe vào/ra/review/cancel.
- `audit_logs`: lưu hành động bảo mật/quản trị và actor thực hiện.

### Đính chính tại quầy trong demo ngoại tuyến

Demo dùng một quỹ chung. Khi hai người đếm khác nhau, người nhận ghi số thực đếm và lý do. Hồ sơ đang chờ sẽ giữ nguyên biên bản giao và chặn mở ca. Admin có thể yêu cầu đếm lại hoặc duyệt số tiền đã kiểm. Người nhận xác nhận lần cuối bằng tài khoản của mình. Ca mới bắt đầu theo số đã duyệt, biên bản ca cũ giữ số ban đầu.

| Sự việc quan sát được | Quyết định và thời điểm ghi sổ | Trạng thái sau xử lý |
|---|---|---|
| Đã ghi phiếu tiền mặt nhưng khách chưa đưa tiền, xe còn ở bãi | Bảo vệ chọn phiếu gốc và ghi lý do. Admin duyệt hủy khoản ghi nhầm. Phần mềm lưu bản phiếu gốc và thông tin quyết định. | Vé còn phí. Cùng ca thì quỹ dự kiến giảm phần ghi nhầm. Qua ca thì giữ số mở ca đã kiểm đếm. Việc hủy phiếu không phát sinh lần thực chi. |
| Đã nhận tiền và cần trả lại khách | Admin duyệt khoản hoàn đủ giá trị phiếu. Chỉ người đang giữ quỹ xác nhận chi khi đã trả tiền, đúng ca và đủ tiền trong quỹ. | Khoản hoàn thuộc ngày và ca thực trả. Xe còn ở bãi thì vé chờ thu lại. Xe đã ra thì giữ trạng thái hoàn tất, xem được phiếu gốc và thực thu ròng 0đ. |
| Đã bấm xe ra nhưng xe còn ở làn | Bảo vệ lập hồ sơ theo đúng sự kiện xe ra. Admin kiểm tra khu gốc còn chỗ, tình trạng thẻ, lượt khác cùng biển và chứng từ. Xung đột giữ hồ sơ chờ xác minh, có thể từ chối có căn cứ. | Khi duyệt thành công, vé về `EXIT_APPROVED`, khu bị chiếm lại một chỗ và RFID gắn lại với vé. Lịch sử giữ lần ra nhầm. Bảo vệ tải lại vé và xác nhận lần mới sau khi thấy xe qua. |

Báo cáo ngày quy khoản ghi thu về ngày lập phiếu, khoản hủy về ngày duyệt hủy, khoản chi hoàn về ngày trả. Tổng chứng từ tiền mặt ròng trong ngày bằng tiền ghi thu trừ ghi hủy và chi hoàn. Khi hủy khoản ghi nhầm từ ca cũ sau khi đã nhận quỹ theo tiền thực đếm, không trừ vào tiền của người nhận thêm lần nữa. Lượt ra hợp lệ quy về ngày xe thực sự qua theo giờ Việt Nam. Ca đã chốt lưu số liệu lúc ký riêng với số lượt ra sau đính chính. Ca lịch sử trước khi có tính năng chụp số liệu lúc ký chỉ hiển thị dữ liệu đã lưu được.

[Mô hình xử lý tiền mặt](phan-tich-nghiep-vu/FR03-dinh-chinh-tien.bpmn) · [Mô hình xử lý xe ra nhầm](phan-tich-nghiep-vu/FR02-xe-ra-nham.bpmn) · [Mô hình giao nhận ca](phan-tich-nghiep-vu/FR03-ban-giao-ca.bpmn)

Đây là To-Be của nhóm. Quyền phê duyệt tại bãi, căn cứ nhận diện người nhận tiền hoàn và cách xử lý khi xe thật còn trong bãi nhưng chỗ hoặc thẻ đã cấp lại cần thống nhất với chủ bãi. Hoàn một phần và đối soát hoàn chuyển khoản nằm ngoài luồng tiền mặt của demo.

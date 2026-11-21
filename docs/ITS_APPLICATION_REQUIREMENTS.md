# ITS Application Requirements

## Domain

Smart Parking / Parking Access Control / Vehicle Identification.

## Problem statement

Bãi giữ xe thủ công dễ ghi sai biển số, khó truy vết khi tranh chấp, và mất thời gian khi xe vào/ra. Hệ thống cần dùng camera như một detector sensor để nhận diện biển số, hỗ trợ operator ra quyết định, lưu event và audit phục vụ vận hành.

## ITS model

```txt
Camera/Image Sensor
-> Detection/OCR Processing
-> Plate Normalization + Quality Assessment
-> Operator Decision Support
-> Entry/Exit Business Logic
-> Event/Audit Logging
```

## Functional requirements

### Đọc theo một lượt gửi xe

FR01, FR02 và FR03 dưới đây là ba yêu cầu nghiệp vụ trong báo cáo. Một lượt bắt đầu khi xe đến Cổng 1 và kết thúc khi bảo vệ xác nhận xe đã rời bãi. Các mã FR1–FR12 ở cuối mục liệt kê chức năng kỹ thuật. Báo cáo Word trình bày sáu sơ đồ ở trang 2–7, ví dụ tính phí ở trang 8 và mười ca nghiệm thu ở trang 10. Gói BPMN gồm sáu mô hình As-Is/To-Be cùng ba mô hình bổ sung về bàn giao ca, đính chính tiền và xác nhận nhầm xe ra. [Báo cáo Word](phan-tich-nghiep-vu/Phan-tich-FR-va-BPMN.docx) · [Tải chín mô hình BPMN có thể chỉnh sửa](phan-tich-nghiep-vu/So-do-BPMN.zip)

**Căn cứ phân tích.** Ba sơ đồ As-Is mô tả quy trình tham chiếu từ tài liệu công khai. Nhóm chưa quan sát trực tiếp một ca tại Cổng 1. Chú thích dưới mỗi hình nêu bước có căn cứ và giả định cần xác minh tại bãi. Ba sơ đồ To-Be trình bày quy trình nhóm đề xuất cho FR01–FR03. Khi khảo sát, nhóm cần lần theo **cùng một vé** từ khi phát, tra vé tại trạm ra, đến khi tìm được khoản thu trong sổ bàn giao. Ghi ai thực hiện, dùng chứng từ nào và xử lý ra sao nếu thiếu vé hoặc thiếu tiền. Nếu thực địa đã dùng thẻ hay phần mềm, sửa đúng bước tương ứng trong sơ đồ As-Is.

### FR01 Ghi nhận xe vào

**Thiết bị đã kiểm tra.** Ngày 21/11/2026, hai lần quét bằng đầu đọc USB 13,56 MHz của nhóm đã tạo và tìm lại cùng vé trên bản demo. Ảnh là dữ liệu mẫu, biển số nhập tay và tiền mặt được mô phỏng. Việc xe qua cổng được ghi bằng nút xác nhận của bảo vệ. Chất lượng camera, OCR, thời gian phục vụ mỗi xe và barie tại Cổng 1 cần nghiệm thu riêng.

**Thử tại bàn.** Cắm đầu đọc vào máy tính, mở Notepad rồi quét cùng một thẻ hai lần. Nếu đầu đọc tự nhập mã, ghi lại độ dài chuỗi, các số 0 ở đầu (nếu có) và việc con trỏ có xuống dòng sau mỗi lần quét hay không. Nếu chưa thấy mã, kiểm tra loại thẻ tương thích và cách đầu đọc giao tiếp với Windows theo model thực tế. Để nghiệm thu FR01–FR02, quét thẻ ở màn hình vào để tạo lượt, rồi quét lại ở màn hình ra để tìm đúng lượt và đối chiếu biển số.

**As-Is cần xác minh.** Giả sử bảo vệ nhìn khu đỗ để xác định còn chỗ, ghi số vé, biển và giờ vào rồi giao vé. Hỏi bảo vệ cách hai làn biết ai được nhận xe khi chỉ còn một chỗ. Câu trả lời quyết định thời điểm hệ thống phải giữ chỗ.

![BPMN As-Is FR01. Bảo vệ kiểm tra khu đỗ rồi phát vé hoặc báo hết chỗ.](phan-tich-nghiep-vu/hinh/FR01-as-is.png)

Ở nhánh “Còn chỗ?”, Học viện Ngân hàng quy định đơn vị giữ xe thông báo và dừng nhận xe khi bãi đầy. Cách đếm chỗ và ghi vé ở Cổng 1 vẫn là giả định. [Học viện Ngân hàng, thông báo 05/05/2026](https://hvnh.edu.vn/ctsv/vn/tintucctsv/-thong-bao-ve-viec-gui-xe-dung-noi-quy-dinh-trong-hoc-vien-878.html)

**To-Be đề xuất.** Tại làn đã gán khu đỗ, bảo vệ quét thẻ RFID, chụp ảnh phía sau xe và đối chiếu biển trên ảnh với kết quả nhận dạng. Khi bảo vệ xác nhận, hệ thống kiểm tra mã thẻ (UID), biển và sức chứa trong cùng giao dịch tạo lượt.

![BPMN To-Be FR01. Bảo vệ và hệ thống phối hợp đọc lại dữ liệu thiếu, kiểm tra điều kiện và lưu lượt vào.](phan-tich-nghiep-vu/hinh/FR01-to-be.png)

Bước kiểm tra ảnh trước khi lưu lượt dựa trên rủi ro đọc sai biển. Một nghiên cứu ghi nhận 229 lần sai trong 2.096 lượt vào. Nhóm đề xuất bảo vệ đối chiếu ảnh và cho chụp lại khi chưa đọc rõ. [Phạm Văn Khoa và cộng sự (2022), Bảng 1, tr. 55](https://jst-ud.vn/jst-ud/article/download/7976/5701/12680#page=5)

| Điều kiện tại làn | Kết quả cần nghiệm thu | Ca thử trong báo cáo |
|---|---|---|
| Thẻ rảnh, biển rõ, khu còn chỗ | Tạo đúng một lượt `IN_PARKING` có thẻ, biển, ảnh, giờ vào, làn, khu và người ghi. Khu đã chọn giảm một chỗ. | V01 |
| Thẻ hoặc biển đang giữ một chỗ | Hiện nguyên nhân và giữ nguyên vé cũ cùng số chỗ. | V02 |
| Hai làn cùng xin chỗ cuối | Chỉ một yêu cầu được nhận. Làn kia nhận thông báo hết chỗ. Gửi lại yêu cầu đã thành công không trừ thêm chỗ. | V03 |
| Thẻ không đọc được hoặc ảnh không đủ để xác nhận | Cho quét hoặc chụp lại. Chỉ tạo lượt sau lần xác nhận có đủ dữ liệu. | V04 |

### FR02 Đối chiếu và duyệt xe ra

**As-Is cần xác minh.** Giả sử bảo vệ nhận vé, tra ghi chép và so biển trước khi chuyển thu phí. Hỏi người phụ trách ca về một trường hợp mất vé hoặc sai biển, ai có quyền quyết định và căn cứ nào được bàn giao cho ca sau.

![BPMN As-Is FR02. Bảo vệ kiểm tra vé và nhờ phụ trách ca xác minh khi thiếu căn cứ.](phan-tich-nghiep-vu/hinh/FR02-as-is.png)

Ở nhánh mất thẻ, KTX ĐH Văn Lang yêu cầu sinh viên báo bảo vệ và cung cấp thông tin về xe. Tại cơ sở Nguyễn Văn Cừ của ĐH Khoa học Tự nhiên, nhân viên lập biên bản và tổ trưởng báo Ban Điều hành. Quyền duyệt tại Cổng 1 còn cần xác minh. [ĐH Văn Lang, nội quy KTX, mục 8](https://fna.vlu.edu.vn/carparkingterm) · [ĐH Khoa học Tự nhiên, ĐHQG-HCM, quy định bãi xe, mục 3](https://sdh.hcmus.edu.vn/wp-content/uploads/2023/02/Quy-%C4%91%E1%BB%8Bnh-c%E1%BB%A7a-b%C3%A3i-xe-sinh-vi%C3%AAn.pdf)

**To-Be đề xuất.** Thẻ tại trạm ra phải tìm được đúng lượt đang giữ chỗ. Hệ thống hiển thị cạnh nhau ảnh vào, ảnh ra và hai biển số. Bảo vệ xác nhận kết quả. Sự kiện bàn giao cho FR03 là **đã duyệt đối chiếu**, xe vẫn chiếm chỗ.

Nếu hai thẻ vật lý trả về cùng một mã, ứng dụng chỉ tra được cùng một lượt từ mã đó. Khi biển xe đang ra khác biển đã lưu, bảo vệ phải chuyển lượt sang bước xác minh theo R01, kể cả khi máy đã đọc thẻ thành công.

![BPMN To-Be FR02. Quét nhầm quay lại tra vé. Báo mất chuyển quản trị viên duyệt hoặc từ chối. Duyệt đối chiếu chuyển FR03.](phan-tich-nghiep-vu/hinh/FR02-to-be.png)

Tại quyết định “Khớp và rõ?”, bảo vệ xem cả ảnh xe. Công an TP.HCM ghi nhận vụ tráo xe có biển số giống nhau. Hình 7b trong nghiên cứu minh họa việc gọi bảo vệ khi dữ liệu lệch. Nhóm đề xuất lưu hai ảnh và lý do duyệt trên cùng lượt. [Công an TP.HCM, vụ tráo xe tại bãi giữ xe](https://congan.com.vn/vu-an/canh-giac-chieu-trao-xe-cu-lay-xe-moi-o-cac-bai-giu-xe_160100.html) · [Phạm Văn Khoa và cộng sự (2022), Hình 7b, tr. 55](https://jst-ud.vn/jst-ud/article/download/7976/5701/12680#page=5)

| Kết quả đối chiếu | Quyết định và dữ liệu cần giữ | Ca nghiệm thu |
|---|---|---|
| Quét nhầm hoặc thẻ không tìm được lượt | Xóa thẻ vừa quét, giữ ảnh ra, tìm vé khác. Vé QR có thể tra theo biển. Với vé RFID phải quét đúng thẻ khi xác nhận. | R01 |
| Khách báo mất thẻ RFID (demo ngoại tuyến) | Bảo vệ ghi làn, biển và thông tin tiếp nhận. Hệ thống lưu người, giờ và gắn vé nếu tìm được. Hồ sơ mở đã gắn vé chặn xe ra. Quản trị viên ghi căn cứ. Nếu từ chối, vé và thẻ cũ giữ nguyên. Nếu duyệt, phải xác minh đúng vé và thẻ thay thế đang rảnh. Hệ thống khóa mã cũ và gắn thẻ mới với vé gốc trong cùng giao dịch. Tiếp tục từ trạng thái hiện tại của vé. | R01 · hồ sơ mất thẻ |
| Tìm được lượt nhưng ảnh mờ, biển lệch một ký tự hoặc còn cảnh báo | Lưu ảnh ra, lý do và trạng thái `NEEDS_REVIEW` trên chính lượt đó. Chặn thu phí và giữ chỗ. | R01 |
| Người có quyền chấp thuận ngoại lệ | Lưu người duyệt, thời gian và lý do rồi chuyển FR03. Tài khoản chỉ xem không được duyệt. Hồ sơ thiếu căn cứ tiếp tục chờ. | R02 |
| Đúng thẻ, hai ảnh rõ, biển khớp và không còn cảnh báo | Khi bảo vệ xác nhận, lưu giờ duyệt, chuyển lượt sang `EXIT_APPROVED` và cho phép báo phí. Tại thời điểm này vẫn chưa có phiếu thu, khu vẫn giữ một chỗ và thẻ chưa được cấp lại. | R03 · bổ sung trong đặc tả này |

### FR03 Tính phí và ghi nhận thanh toán

**As-Is cần xác minh.** Giả sử bảo vệ tra giờ vào, báo phí, kiểm tiền rồi ghi sổ. Cần đối chiếu cách tính của hai ca cho cùng một vé đến trạm ra đúng 23 giờ và xem chứng từ bảo vệ dùng khi khách báo đã chuyển khoản.

![BPMN As-Is FR03. Bảo vệ tra phí, kiểm tra tiền, ghi thu hoặc giữ trạng thái chờ.](phan-tich-nghiep-vu/hinh/FR03-as-is.png)

Theo quy trình của bệnh viện, nhân viên đối chiếu vé với xe, khách trả phí niêm yết rồi mới đưa xe ra. Cách ghi sổ, bàn giao tiền cuối ca và mốc phụ thu 23 giờ tại Cổng 1 còn cần xác nhận. [BVĐK khu vực miền núi phía Bắc Quảng Nam, Điều 6](https://www.bvbqn.vn/download?file=.%2Fupload%2F2026%2F01%2F23%2F176914114964.Q%C4%90i.BVDKKVMNPB.22.01.2026.signed.signed.signed.signed.pdf#page=3)

**To-Be đề xuất.** Sau FR02, hệ thống chốt giờ báo phí và dùng biểu phí đã lưu tại lúc vào. Bảo vệ nhận tiền mặt hoặc cho khách quét VietQR gắn với lượt. Hệ thống ghi một phiếu thu khi đủ bằng chứng nhận tiền. Sau khi xe qua, bảo vệ xác nhận để đóng lượt, trả thẻ và cộng một chỗ.

![BPMN To-Be FR03. Hai nhánh tiền mặt và chuyển khoản hội tụ tại bước ghi phiếu thu, sau đó bảo vệ xác nhận xe đã ra.](phan-tich-nghiep-vu/hinh/FR03-to-be.png)

Điều 6 đặt việc trả phí trước khi xe rời bãi. Nhóm tách hai bước trong phần mềm. Khi nhận đủ tiền, hệ thống ghi một phiếu thu. Chỉ sau khi bảo vệ xác nhận xe đã qua, hệ thống mới đóng lượt và giải phóng thẻ. [BVĐK khu vực miền núi phía Bắc Quảng Nam, Điều 6](https://www.bvbqn.vn/download?file=.%2Fupload%2F2026%2F01%2F23%2F176914114964.Q%C4%90i.BVDKKVMNPB.22.01.2026.signed.signed.signed.signed.pdf#page=3)

| Tình huống | Kết quả cần nghiệm thu | Ca thử trong báo cáo |
|---|---|---|
| Xe vào 22 giờ 50, được duyệt lúc 22 giờ 59 phút 59 giây hoặc đúng 23 giờ | Theo phương án ở trang 8, hai kết quả lần lượt là 5.000 và 10.000 đồng. Đơn vị quản lý phải duyệt biên đúng 23 giờ, xe vào sau mốc và lượt qua nhiều đêm trước khi dùng mức này. | P01 |
| Phí 10.000 đồng, khách đưa 5.000 đồng rồi bổ sung đủ tổng cộng 20.000 đồng | Lần đầu chưa có phiếu. Khi nhận đủ, ghi thu 10.000 đồng và tiền thừa 10.000 đồng. Gửi lại vẫn chỉ có một phiếu. | P02 |
| QR đã hiển thị, giao dịch chưa về hoặc sai mã, sai số tiền | Giữ chờ. Chỉ ghi thu khi xác minh khoản ghi có đúng tài khoản nhận, mã lượt, số tiền và thời hạn. Một tham chiếu ngân hàng chỉ dùng một lần. | P03 |
| Đã có phiếu nhưng xe chưa qua | Giữ chỗ. Khi bảo vệ xác nhận xe ra, chỉ cộng lại một chỗ kể cả khi thao tác bị gửi hai lần. | P04 |

### Phần việc còn lại trước khi triển khai

| Nghiệp vụ | Căn cứ trong bản phần mềm hiện có | Quyết định hoặc thay đổi cần thực hiện |
|---|---|---|
| FR01 | Đã thử đầu đọc thật ở cả hai màn hình, kiểm tra trùng thẻ và biển trong giao dịch tạo vé. | Demo đã giữ chỗ theo khu trong cùng giao dịch với vé. Cần xác nhận sơ đồ làn và sức chứa tại bãi. |
| FR02 | Tra thẻ chọn đúng lượt, hiển thị ảnh vào cạnh ảnh ra. Vé sai biển chờ duyệt, lưu người duyệt, thời gian và căn cứ. | Demo có hồ sơ mất thẻ, cho quản trị viên ghi căn cứ, từ chối hoặc cấp thẻ thay thế trên vé gốc. Chốt người có thẩm quyền và chứng từ tại bãi. |
| FR03 | Vé RFID và QR đã duyệt ở `EXIT_APPROVED`. Vé có biểu phí cần phiếu thu trước khi xác nhận xe qua. Vé lịch sử đã đóng vẫn tra được phiếu cũ. | Xác nhận đề xuất phụ thu sau 23 giờ và quy tắc nhiều đêm. Trong demo, xe đã trả tiền vẫn chiếm chỗ cho tới khi bảo vệ xác nhận xe qua. |

Nguồn đối chiếu phần mềm gồm [quy tắc nghiệp vụ](BUSINESS_RULES.md) và [ma trận yêu cầu, mã nguồn và kiểm thử](REQUIREMENTS_TRACEABILITY.md).

### Kịch bản vận hành và nghiệm thu tại Cổng 1

Mỗi dòng là một tình huống để bảo vệ, người phụ trách ca và nhóm phát triển cùng diễn tập. **Có trong ứng dụng** nghĩa là đã có luồng phần mềm. **Thực địa** cần quan sát với người hoặc thiết bị tại bãi. **Chờ quy định** cần người quản lý quyết định. **Còn thiếu** là hành vi mục tiêu cần phát triển nếu đưa vào phạm vi nghiệm thu.

#### Xe đến và nhận chỗ

| Mã | Tình huống | Ai làm gì và căn cứ để kết thúc | Mức hiện tại |
|---|---|---|---|
| V1 | Xe đến bình thường | Bảo vệ quét thẻ, kiểm ảnh và biển. Tra lại phải thấy đúng một lượt mở. | Đã thử thẻ thật, ảnh mẫu |
| V2 | Quét liên tiếp hoặc hai máy dùng cùng mã thẻ | Giữ lượt thành công đầu tiên. Nhân viên tra lại thẻ trước khi cấp. Thử hai yêu cầu đồng thời và đếm đúng một lượt mở. | Có trong ứng dụng |
| V3 | Biển đã ở trong bãi nhưng khách mang thẻ khác | Tra vé cũ và đối chiếu xe. Không phát lượt thứ hai cho cùng biển đang mở. | Có trong ứng dụng |
| V4 | Đầu đọc hỏng, thẻ hỏng hoặc nhân viên quên quét | Bảo vệ thử lại ở đúng ô nhập. Nếu làn bắt buộc RFID thì dừng cấp vé cho tới khi có phương án dự phòng được duyệt. Hiện bỏ trống thẻ sẽ cấp vé QR. | Chờ quy định và cấu hình làn |
| V5 | Khu đầy, hai làn xin chỗ cuối hoặc một khu tạm đóng | Quản lý xác nhận sức chứa sử dụng được. Thử lại với hai làn và một chỗ trống: đúng một xe được nhận. Nếu chuyển khu phải ghi đúng khu thực tế. | Demo có V1/V2 dùng chung một chỗ ở A, V3 có tám chỗ ở B, V4 thuộc C tạm đóng. Vé trước khi bổ sung phân khu giữ nguyên dữ liệu và chưa xác định khu. |
| V6 | Ảnh tối, lóa, hai xe trong khung, biển bị che hoặc không đọc được | Bảo vệ yêu cầu chụp lại đúng xe. Chỉ nhập tay khi nhìn rõ biển. Nếu chưa xác định được xe, giữ chờ theo phương án của ca. Chạy lại với ảnh ngược sáng và ban đêm tại làn. | Có luồng chụp lại và nhập tay; cần thực địa |
| V7 | Sai loại xe hoặc chọn nhầm biển trước khi lưu | Sửa bản nháp trước khi xác nhận. Nếu đã cấp, đối chiếu vé gốc và báo người có quyền xử lý; giữ chứng từ của thay đổi. | Có bản nháp; quy trình đính chính vé đã cấp cần chốt |

#### Đối chiếu và quyết định ở cổng ra

| Mã | Tình huống | Ai làm gì và căn cứ để kết thúc | Mức hiện tại |
|---|---|---|---|
| R1 | Thẻ tìm đúng lượt, ảnh và biển khớp | Bảo vệ đối chiếu hai ảnh. Sau xác nhận, vé RFID ở `EXIT_APPROVED`, thẻ còn bận và phí đã chốt. | Có trong ứng dụng |
| R2 | Thẻ thất lạc, mã không tìm thấy, khách chỉ nhớ biển | Ghi giờ, làn, vé nghi liên quan và người tiếp nhận. Giữ vé mở, chuyển phụ trách ca xác minh. Cần quyết định ai được kết luận, căn cứ nào được chấp nhận và xử lý thẻ cũ ra sao. | Demo ghi hồ sơ ở Xe ra, tra theo biển và chuyển sang Cần kiểm tra. Hồ sơ mở giữ vé tại bãi. Khi duyệt, quản trị viên khóa mã cũ, gắn thẻ thay thế vào chính vé đó. Hồ sơ chưa rõ lượt có thể ghi nhận và từ chối có căn cứ. |
| R3 | Thẻ đọc được nhưng biển lệch hoặc nghi khách cầm nhầm thẻ | Không coi riêng mã thẻ là bằng chứng đúng xe. Bảo vệ lưu lần đối chiếu, xem hai ảnh. Khi còn `NEEDS_REVIEW` phải chặn thu tiền. | Có trong ứng dụng; hai thẻ vật lý cùng mã cho cùng kết quả tra cứu |
| R4 | Đã từ chối, xe đến lại với ảnh hoặc biển đúng | Trong **Cần kiểm tra**, chọn **Cho đối chiếu lại tại làn**, ghi lý do, quét lại thẻ và chụp mới. Cùng một vé giữ thẻ từ đầu tới cuối. Lần bị từ chối còn ảnh, biển, thời điểm và người xử lý. | Có trong ứng dụng |
| R5 | Người trực muốn duyệt ngoại lệ nhưng ca yêu cầu cấp trên | Xem ảnh, kiểm tra căn cứ, ghi ai duyệt. Thử bằng tài khoản chỉ xem và tài khoản vận hành. Hiện operator và admin đều được duyệt có lý do; hỏi bãi có yêu cầu trưởng ca riêng hay không. | Có phân quyền hiện tại; chờ quy định |
| R6 | Đã duyệt ra nhưng xe quay đầu vào bãi | Thẻ tiếp tục bận. Bảo vệ ghi lại vé chờ và bàn giao. Cần thống nhất lúc nào hủy duyệt, ai có quyền và có tính lại khoảng thời gian xe ở thêm hay không. | Có giữ thẻ; còn thiếu luồng thu hồi quyết định |
| R7 | Vé QR mới và vé QR lưu từ phiên bản cũ | Đối chiếu xong vẫn giữ lượt mở. Vé có biểu phí cần phiếu thu trước khi xác nhận xe qua. Tra lại vé lịch sử đã đóng bằng phiếu cũ. | Có trong ứng dụng; việc sử dụng vé QR tại Cổng 1 cần xác nhận |

#### Tính phí, nhận tiền và cho xe qua

| Mã | Tình huống | Ai làm gì và căn cứ để kết thúc | Mức hiện tại |
|---|---|---|---|
| P1 | Đổi giá khi xe vẫn đang gửi hoặc chưa bật giá cho loại xe | Quản lý thiết lập giá. So cùng một vé trước và sau thay đổi: vé giữ biểu phí lúc cấp; xe RFID mới chỉ được nhận khi loại xe có giá đang bật. | Có trong ứng dụng |
| P2 | Qua đúng 23 giờ, vào sau 23 giờ hoặc gửi nhiều đêm | Quản lý ký bảng ví dụ với giờ vào, giờ duyệt, số đêm và số tiền. Kèm ca 22:59:59, 23:00:00 và qua hai đêm. Demo đang dùng 5.000 đ cố định mỗi lượt xe máy. | Chờ quy định và triển khai phụ thu theo mốc giờ |
| P3 | Khách đưa thiếu, vừa đủ hoặc cần trả tiền thừa | Bảo vệ nhập tiền nhận, kiểm tiền thừa và xác nhận. Phiếu ghi phí, tiền nhận, tiền trả lại, người và giờ thu. Thử một lượt với cả ba số tiền. | Có trong ứng dụng |
| P4 | QR đã hiện nhưng tiền chưa về, sai số tiền hoặc sai nội dung | Giữ chờ. Đối chiếu giao dịch đúng vé và số tiền. Chụp màn hình QR không thay thế phiếu thu. Kiểm tra bằng dữ liệu ngân hàng mô phỏng. | Có kiểm thử mô phỏng; kết nối thật cần nghiệm thu riêng |
| P5 | Hai máy cùng thu, nhấn thu hai lần hoặc mạng ngắt sau khi gửi | Tra vé và mã phiếu trước khi thử lại. Gửi lại cùng một lần thu chỉ sinh một phiếu. Nếu đã hủy phiếu và thực thu lại, tra được cả phiếu gốc, hồ sơ và phiếu mới. | Có kiểm thử đồng thời và gửi lại |
| P6 | Khách trả tiền mặt rồi ngân hàng báo có, trả hai lần hoặc đề nghị hoàn | Phụ trách ca đối chiếu giao dịch thật và phiếu gốc. Ghi một vụ chênh lệch để xử lý theo quy định; không tạo thêm phiếu gửi xe cho cùng khoản đã thu. | Demo hỗ trợ hủy ghi thu nhầm, duyệt và chi hoàn tiền mặt trên phiếu gốc; bãi cần chốt thẩm quyền và quy trình hoàn chuyển khoản |
| P7 | Đã thu nhưng xe chưa qua, bị kẹt hoặc người trực bấm hai lần | Chỉ xác nhận sau khi quan sát xe đã qua. Trước đó thẻ bận; sau đó một mốc rời bãi và một sự kiện hoàn tất. | Có trong ứng dụng; barie và cảm biến cần thực địa |
| P8 | Đã bấm “xe đã ra” nhầm khi xe còn trong bãi | Bảo vệ báo ngay vé, giờ, làn và sự việc để phụ trách ca đối chiếu xe, thẻ và phiếu. Cần quy định sửa sai có lưu dấu, nhất là khi thẻ đã cấp lại. | Demo cho admin duyệt đính chính, giữ hồ sơ khi khu, thẻ hoặc biển xung đột; lượt ra hợp lệ được tính lại theo ngày và ca |

**BPMN To-Be bổ sung cho P6 và P8**

![Phân biệt hủy ghi thu và chi hoàn tiền mặt](phan-tich-nghiep-vu/hinh/FR03-dinh-chinh-tien.png)

![Duyệt đính chính xe ra nhầm, giữ hồ sơ nếu xung đột](phan-tich-nghiep-vu/hinh/FR02-xe-ra-nham.png)

[Mô hình P6](phan-tich-nghiep-vu/FR03-dinh-chinh-tien.bpmn) · [Mô hình P8](phan-tich-nghiep-vu/FR02-xe-ra-nham.bpmn) · [Quy tắc và thời điểm ghi sổ](BUSINESS_RULES.md#đính-chính-tại-quầy-trong-demo-ngoại-tuyến)

#### Thiết bị, sự cố và bàn giao ca

**BPMN To-Be bổ sung cho FR03.** Khi ca A thu 3.000đ lúc 21:59 và ca B xác nhận xe qua lúc 22:01, hai ca xử lý cùng một vé. Ca A có một phiếu thu và ca B có một lượt xe ra. Việc đổi ca không tính lại phí. [Mở mô hình BPMN để chỉnh sửa](phan-tich-nghiep-vu/FR03-ban-giao-ca.bpmn)

![BPMN bàn giao quỹ và vé đã thu đang chờ ra giữa hai bảo vệ](phan-tich-nghiep-vu/hinh/FR03-ban-giao-ca.png)

Quy tắc phân ca là đề xuất của nhóm cho demo. Sổ tay vận hành mẫu mô tả thu ngân kết ca bằng báo cáo riêng và đối chiếu tiền thực tế, gồm cả chênh lệch. Texas A&M công bố một khoảng thời gian cho xe rời nhà xe sau khi trả tiền. Giờ đổi ca, cách xử lý chênh quỹ và thời hạn ra cổng ở Cổng 1 cần khảo sát với người vận hành. [Sổ tay vận hành, mục 5.1, 5.4 và 5.12](https://s3.wp.wsu.edu/uploads/sites/216/2016/07/Appendix-A-Sample-Parking-Garage-Operations-Manual.pdf#page=31) · [Texas A&M Transportation Services](https://parking.tamu.edu/Parking/visitor.aspx)

| Mã | Tình huống | Ai làm gì và căn cứ để kết thúc | Mức hiện tại |
|---|---|---|---|
| S1 | Máy báo mất kết nối ngay sau nút xác nhận | Bảo vệ tra trạng thái vé, sự kiện và biên nhận. Diễn tập cả hai trường hợp: máy chủ chưa ghi và đã ghi nhưng mất phản hồi. Chỉ gửi lại bước còn thiếu. | Có tra cứu; đã quan sát máy chủ demo mất kết nối trước khi ghi |
| S2 | Mất điện hoặc mất kết nối kéo dài qua lúc đổi ca | Nếu bãi cho phép xử lý dự phòng, đánh số phiếu tại làn, ghi giờ thực tế, biển, người giữ sổ và khoản thu. Khi phục hồi, ghép từng phiếu với vé hoặc biên nhận, đánh dấu đã đối soát. | Chờ quy định; chưa có đồng bộ giao dịch ngoại tuyến |
| S3 | Máy ảnh, bộ nhớ hoặc cơ sở dữ liệu lỗi giữa lúc ghi | Không xác nhận thành công dựa vào màn hình chờ. Kiểm tra vé, ảnh và phiếu còn đọc được. Quản trị thử đầy đĩa và khôi phục ở bản sao; bảo vệ chuyển sang cách tiếp nhận đã được bãi duyệt. | Cần diễn tập lỗi thiết bị và lưu trữ |
| S4 | Máy chủ khởi động lại, phiên hết hạn hoặc đổi nhân viên khi đang thao tác | Đăng nhập lại đúng tài khoản, tra lượt đã lưu. Diễn tập hai nhân viên nối ca: không gửi nhầm vé hoặc ảnh của người trước. | Có kiểm thử phiên và khởi động lại |
| S5 | Đổi người trực khi xe đã trả tiền và chưa ra | Người giao đếm tiền, ghi lý do nếu lệch và chốt danh sách vé đã thu chờ ra. Người nhận đếm lại, nhận quỹ bằng tài khoản của mình và tra vé để xác nhận khi xe qua. | Demo dùng một quỹ. Khi đếm lệch, lưu biên bản và chờ admin duyệt số xác minh hoặc yêu cầu đếm lại. Hồ sơ chờ duyệt theo dõi ở mục Cần kiểm tra. Bãi cần xác nhận quy định bàn giao thực tế. |
| S6 | Xe vào hôm trước, ra hôm sau; xe thử ra nhưng bị từ chối | Đối chiếu báo cáo ngày với mốc xe qua. Lượt vào tính ngày vào, lượt ra mới tính ngày qua. Vé QR cũ đã hoàn tất dùng giờ ra lưu trên vé. | Có kiểm thử ngày chỉ có lượt ra và ngày chỉ có cảnh báo. Lần lệch biển, yêu cầu kiểm tra và thao tác nhập tay tính theo ngày xảy ra từng lần, kể cả khi vé được xử lý lại. |
| S7 | Bản sao lưu thiếu ảnh hoặc khôi phục sai mốc | Quản trị phục hồi vào thư mục thử. Lấy một vé đang mở và một vé đã thu để đối chiếu trạng thái, ảnh, phiếu, rồi xác định khoảng thời gian cần đối soát lại. | Có công cụ sao lưu/phục hồi; cần bãi xác nhận thời gian phục hồi chấp nhận được |
| S8 | Mưa lớn, xếp hàng, xe bám đuôi, barie lỗi hoặc có tình huống khẩn cấp | Người trực làm theo phương án hiện trường của bãi. Sau khi ổn định, đối chiếu lượt xe quan sát được với vé và ghi ngoại lệ. Thử barie bằng thiết bị mô phỏng trước; nghiệm thu an toàn thiết bị do đơn vị tại chỗ tổ chức. | Cần thực địa; xác nhận trong phần mềm hiện do con người thực hiện |
| S9 | Khách tranh chấp, sai lệch tiền, hoặc cần xem lại ảnh | Tra theo mã vé, xác định ảnh, người thao tác, mốc duyệt và phiếu. Thống nhất ai được xem/xuất, nơi tiếp nhận khiếu nại và thời hạn lưu dữ liệu với đơn vị vận hành. | Có ảnh, sự kiện, phiếu và quyền truy cập; chờ quy định tại bãi |

**Mẫu ghi một sự việc hoặc bàn giao trên giấy khi cần.** Mã sự việc ___ · Ngày giờ thực tế ___ · Cổng/làn ___ · Mã vé/phiếu ___ · Việc đã quan sát ___ · Trạng thái vé và phí đã tra ___ · Biện pháp tại làn ___ · Người xử lý ___ · Người nhận bàn giao ___ · Kết quả đối soát và giờ đóng ___. Trường chưa xác minh ghi “chờ xác minh”. Khi dùng dữ liệu minh họa để bảo vệ đồ án, che mã thẻ và thông tin khách.

**Khi gặp trường hợp ngoài danh sách.** Bảo vệ tra ba dữ kiện trên cùng vé: xe còn ở bãi hay đã quan sát thấy qua cổng, hệ thống đang ghi trạng thái nào, đã có chứng từ thu hay chưa. Nếu ba dữ kiện mâu thuẫn, ghi sự việc, giữ chứng từ và chuyển người phụ trách ca quyết định. Sau khi đối soát, ghi kết quả và biến trường hợp đó thành một ca kiểm thử mới. Trường hợp khẩn cấp thực hiện theo phương án hiện trường trước.

**Một buổi nghiệm thu tại bãi.** Người phụ trách chọn một lượt bình thường, một lượt gặp ngoại lệ và một lần bàn giao. Bảo vệ thực hiện, một thành viên ghi thời gian từng bước và mã bằng chứng, thành viên khác đối chiếu với FR01–FR03. Riêng V5 cần hai người ở hai làn. Ghi rõ kết quả thực hiện, kết quả mong đợi, sai lệch, người xác nhận và ngày thử lại. Không đưa doanh thu, điều khiển cổng hoặc giao dịch ngân hàng thật vào buổi diễn tập nếu bãi chưa thống nhất phạm vi.

### Các chức năng kỹ thuật

| ID | Requirement |
|---|---|
| FR1 | Nhận ảnh xe vào/ra từ UI hoặc API |
| FR2 | Detect/OCR biển số từ ảnh |
| FR3 | Chuẩn hóa biển số Việt Nam |
| FR4 | Tạo ticket xe vào |
| FR5 | Chặn trùng biển số đang có ticket mở |
| FR6 | Xử lý xe ra theo ticket |
| FR7 | Đối chiếu biển số vào/ra |
| FR8 | Đánh dấu review khi mismatch hoặc OCR confidence thấp |
| FR9 | Cho operator/admin resolve ticket cần review |
| FR10 | Cho admin hủy ticket có lý do |
| FR11 | Lưu parking event và audit log |
| FR12 | Cung cấp API phân quyền theo role |

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR1 | Không expose internal filesystem paths mặc định |
| NFR2 | API write routes phải yêu cầu bearer token role phù hợp |
| NFR3 | Có rate limit cơ bản cho write routes |
| NFR4 | Password user nội bộ phải hash bằng PBKDF2 |
| NFR5 | Có lockout sau nhiều lần login sai |
| NFR6 | SQLite schema migration phải backward-compatible |
| NFR7 | Có test cho nghiệp vụ chính và security rules |

## Actors

| Actor | Role |
|---|---|
| Driver | Đưa xe vào/ra bãi |
| Camera sensor | Cung cấp ảnh đầu vào |
| Operator | Xác nhận xe vào/ra, resolve mismatch |
| Admin | Quản trị, hủy ticket, xem audit |
| Viewer | Chỉ xem logs/tickets |

## Measurable metrics

- OCR exact-match accuracy.
- Manual correction rate.
- Mismatch rate.
- Average processing latency.
- Number of tickets requiring review.
- Failed login count / lockout events.

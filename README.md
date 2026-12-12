# Bãi đỗ xe thông minh — đồ án phần mềm quản lý xe vào/ra

SPA HTML/CSS/JavaScript + FastAPI + SQLite, nhận dạng biển số có người đối chiếu, quản lý vé, biểu phí, thanh toán và audit. Phạm vi học thuật đã chốt: **phần cứng mô phỏng**. Model vision/detector là thành phần tích hợp có sẵn, không nhận là mô hình tự huấn luyện.

## Bắt đầu

Môi trường đã chọn để tái lập: **Windows x64, Python 3.14, Node.js 26.13.0**. Mở PowerShell ở thư mục chứa README:

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements/windows-py314.lock.txt
.venv\Scripts\python.exe -m pip check
```

Lock gồm cả dependency test/local OCR. Nếu chỉ dùng web và vision đã cấu hình, có thể cài `requirements_web.txt`; đó không phải bộ cài đầy đủ của regression. Không cần Node cho runtime SPA, chỉ cần khi kiểm thử JavaScript.

Để một thành viên tự trình bày luồng xe vào, thu tiền và trả chỗ, dùng [kịch bản 5 phút và hai ảnh mẫu](docs/DEFENSE_GUIDE.md#demo-5-phút-cho-người-trực-làn).

## Hai cách mở app

| Mục đích | Lệnh | Dữ liệu và kết nối |
|---|---|---|
| Demo ngoại tuyến trên máy bảo vệ | `start_demo.bat` | `http://127.0.0.1:8001`, DB riêng trong `work/offline-demo`; OCR nhập tay, bank tắt, thiết bị mô phỏng |
| Dùng cấu hình/dữ liệu hiện có | `start.bat` | `http://127.0.0.1:8000`, đọc `.env`; không tạo tài khoản demo hoặc đăng nhập MB |

### Dùng điện thoại thứ hai làm màn hình QR tại quầy

1. Cho điện thoại và laptop dùng chung Wi-Fi riêng của quầy. Trên laptop chạy `ipconfig` để xem IPv4 của bộ điều hợp Wi-Fi. Ví dụ với laptop có IP `192.168.1.20`, chạy `.venv\Scripts\python.exe scripts/serve.py --demo --display-host 192.168.1.20 --open-browser`. Thay địa chỉ ví dụ bằng IP thật. Màn hình bảo vệ ở cổng 8001 trên laptop, điện thoại dùng cổng 8002. Nếu Windows hỏi quyền mạng, chọn mạng riêng.
2. Trong **Thanh toán → Ghép màn hình khách**, dùng camera điện thoại 2 quét mã ghép và mở trang. Giữ trang này ở phía khách. Điện thoại nhớ lần ghép khi địa chỉ và dữ liệu ứng dụng giữ nguyên.
3. Bảo vệ đối chiếu đúng thẻ/vé và biển số, mở **Thu tiền → Hình thức thu → Chuyển khoản · màn hình khách**. Điện thoại tự hiện QR của vé và phí đã chốt. Mỗi màn hình phục vụ một làn thu. Muốn đổi lượt đang hiển thị, mở lại vé đó và chọn **Dừng hiển thị QR**. Dừng hiển thị chỉ ẩn mã trên màn hình; nếu khách có thể đã chuyển, kiểm tra giao dịch trước khi đổi hình thức thu.
4. Trong demo, QR ghi rõ số tiền mô phỏng. Bấm **Mô phỏng tiền đã vào** trên laptop để tạo phiếu thu thử. Trong bản có MB đã kết nối và kích hoạt, dùng `.venv\Scripts\python.exe scripts/serve.py --display-host 192.168.1.20 --open-browser` với IP của laptop (cổng 8000/8001). Khách quét bằng app ngân hàng trên máy của họ, kiểm tra số tiền và xác nhận. Màn hình báo **Đã thanh toán** sau khi có phiếu thu từ đối soát. Bảo vệ vẫn xác nhận xe đã ra sau khi quan sát xe qua.

Trang điện thoại chỉ đọc mã hiện tại. Khi mất kết nối, mã bị ẩn. Khi khởi động lại, mở lại vé đang thu và chọn lại màn hình khách để hiển thị mã còn hiệu lực.

Hai launcher dùng `.venv` nếu có, kiểm tra dependency/cổng/signing key, chỉ mở browser sau readiness đạt. Nếu cổng đã dùng, không dừng process khác; chọn `--port` khác bằng CLI.

```powershell
.venv\Scripts\python.exe scripts/serve.py --demo --open-browser
.venv\Scripts\python.exe scripts/serve.py --check
.venv\Scripts\python.exe scripts/serve.py --open-browser
```

Tài khoản **chỉ trong demo ngoại tuyến**:

| Vai trò | Tên | Mật khẩu demo công khai |
|---|---|---|
| Quản trị | admin | ItsDemo@2026A |
| Điều hành | operator | ItsDemo@2026O |
| Chỉ xem | viewer | ItsDemo@2026V |

Demo có nhãn trên trang đăng nhập và các màn hình nghiệp vụ; mỗi lần khởi động có signing key mới nên cần đăng nhập lại. Không tạo prediction OCR giả. Dữ liệu demo được giữ qua lần mở lại; muốn buổi demo trắng dùng `--demo-dir work/demo-buoi-moi` với thư mục rỗng. Script từ chối thư mục đang có dữ liệu không mang marker demo.

## Cấu hình runtime hiện có

`.env.example` chỉ là mẫu; không ghi đè `.env` đang dùng. Tạo khóa ký bằng `python scripts/configure_security.py` nếu chưa có. Không đưa `.env`, `.mb_bridge_token`, DB, ảnh khách hoặc log vận hành vào Git. Mặc định runtime ở `~/plate_demo_data`; `ITS_BASE_DIR` có thể đổi. `ITS_LOAD_ENV=false` dùng cho demo/test để không nạp cấu hình cá nhân.

Vision chọn bằng `ITS_OPENAI_VISION_MODEL`, `ITS_OPENAI_BASE_URL`, `ITS_OPENAI_API_MODE`; cần provider/9Router đang chạy và khóa hợp lệ. Không có model cố định trong kiến trúc. Webcam trình duyệt cần localhost/HTTPS và quyền camera; chưa có kết nối IP/RTSP thật. MB worker khởi động riêng bằng `scripts/start_mb_bridge.py`; khởi động worker không đồng nghĩa đã đăng nhập. Xem `docs/MB_INTEGRATION.md` và `docs/AUTO_MB_AND_FAST_GATE.md`.

Tại **Xe vào → Mở camera**, chọn nguồn video và kiểm tra hình trực tiếp. Nếu dùng iPhone qua USB, phần mềm webcam trên máy phải cung cấp nguồn video của iPhone cho Edge. Chọn ô **Quẹt thẻ để chụp** và quẹt đầu đọc ở chế độ bàn phím kết thúc bằng Enter. Ảnh tĩnh và thẻ được giữ cùng nhau trong khi đọc biển. Đối chiếu ảnh, sửa biển nếu cần rồi bấm **Xác nhận xe vào**. Camera tiếp tục mở cho xe kế tiếp. Trong demo ngoại tuyến, nhập biển trên ảnh bằng tay.

**Trạm xe vào dùng iPhone và RFID trên Windows.** Khi hệ thống chưa chạy, mở `start_tram_xe_vao.bat` để khởi động Camo Studio và ứng dụng bãi xe. Mở Camo Camera trên iPhone và chọn iPhone làm nguồn trong Camo Studio lần đầu. Trong cùng trình duyệt và địa chỉ trạm, vào **Xe vào → Mở camera**, cấp quyền, chọn **Camo** và nhìn thấy biển số rồi tích **Dùng máy này làm trạm xe vào**. Lần sau, sau khi đăng nhập bằng tài khoản có quyền ghi vé, trạm vào thẳng **Xe vào**, mở đúng nguồn đã lưu và đặt con trỏ vào ô quẹt thẻ. Nếu USB bị rút, cắm lại và giữ Camo mở trên iPhone. Khi Windows báo lại thiết bị video, trạm tự kết nối lại. Camo có thể vẫn phát khung xám khi mất iPhone, nên kiểm tra hình biển số trước khi quẹt. Đầu đọc RFID USB gửi mã thẻ như bàn phím, kết thúc bằng Enter. Bỏ tích chế độ trạm để đổi camera hoặc quay lại màn Tổng quan khi đăng nhập.

## Luồng nghiệp vụ

1. Chọn/chụp ảnh; kiểm tra biển nhận dạng hoặc nhập tay đầy đủ, rồi xác nhận xe vào.
2. Xe ra chỉ tự chọn vé khi có một biển khớp chính xác; lệch biển vào NEEDS_REVIEW.
3. Operator/admin xử lý review; admin hủy có lý do. Viewer chỉ xem.
4. Biểu phí chỉ bắt đầu dùng sau khi admin xác nhận bật; mỗi vé giữ snapshot riêng. Vé đủ điều kiện mới được thu, receipt idempotent.
5. QR/order được lưu trên server; MB mất phiên không được tự báo đã thu. Đối soát đọc tiền vào, không có chức năng chuyển tiền.

**Dùng thẻ RFID USB ở làn.** Quản trị viên bật biểu phí của loại xe trước khi cấp thẻ. Ở màn hình **Xe vào**, đặt con trỏ trong ô **Thẻ RFID**, quét thẻ rồi xác nhận biển và ảnh. Ở màn hình **Xe ra**, quét vào ô **Tra thẻ RFID**, nhấn Enter hoặc bấm **Tra thẻ**. Đối chiếu ảnh lúc vào với ảnh xe ra. Nếu vé cần kiểm tra, người duyệt ghi căn cứ trước khi chấp thuận. Hệ thống chốt phí ở thời điểm duyệt. Sau khi thu tiền và xe đã qua cổng, mở vé và bấm **Xác nhận xe đã ra** để trả thẻ về trạng thái có thể cấp lại. Ô quét nhận chuỗi số hoặc hex liền nhau và giữ số 0 đầu. Cần thử đầu đọc 13,56 MHz của nhóm tại máy vận hành để xác nhận định dạng mã và phím kết thúc.

Ảnh JPG/PNG/WEBP tối đa 10 MB, validate nội dung và giới hạn pixel. Token quét gắn ảnh/người dùng. Nhiều biển, bất đồng engine, kết quả không đủ chắc chắn cần người kiểm tra; không đổi B/8 hoặc O/0 khi đối chiếu định danh.

## Kiểm thử và báo cáo

Kiểm tra code trước khi chạy regression (các công cụ này chỉ dùng lúc phát triển):

```powershell
.venv\Scripts\python.exe -m pip install -r requirements_dev.txt
npm ci --ignore-scripts --no-audit --no-fund
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
npm run lint
npm run format:check
```

Ruff kiểm tra Python đang dùng trong `api`, `backend`, `integrations`, `scripts`,
`tests`; ESLint kiểm tra JavaScript và Prettier thống nhất JS/CSS/HTML. Thư viện
vendor, model người khác cung cấp và bản lưu lịch sử không thuộc phạm vi format.
Các script CLI được phép chuẩn bị đường dẫn/môi trường trước import ứng dụng
(`E402`); code còn lại vẫn kiểm tra thứ tự import. Các comment `global`/`exported`
ghi rõ hàm dùng chung giữa những script được nạp trong `index.html`.

Để tự format: `.venv\Scripts\python.exe -m ruff format .` và `npm run format`.
Đọc lại diff trước khi dùng `ruff check --fix`; không tự bỏ kiểm tra có tác dụng
phụ, chẳng hạn truy cập `URL.port` để xác thực cổng. CI chạy từng kiểm tra thành
bước riêng để một bước sau thành công không che mất lỗi ở bước trước.

```powershell
.venv\Scripts\python.exe scripts/isolated_checks.py --coverage --output-dir work/submission-checks
.venv\Scripts\python.exe scripts/demo_acceptance.py --output work/demo-acceptance.json
```

Runner tạo checkout và DB tạm, tắt bank/vision thật. Có JUnit, Node output, line/branch coverage và source manifest. Không dùng số test lịch sử để xác nhận bản source mới. Workflow `.github/workflows/checks.yml` tự chạy khi push hoặc mở pull request. Xem kết quả và tải báo cáo kiểm thử tại tab Actions của repository.

## Đo OCR có ground truth

```powershell
python scripts/field_evaluate.py prepare path/to/images work/field/labels.csv
# Người gán nhãn và người review độc lập hoàn thành CSV; không dùng OCR để tự điền nhãn test.
python scripts/field_evaluate.py validate work/field/labels.csv
python scripts/field_evaluate.py run work/field/labels.csv --output work/field/local-test.json
# Chỉ thêm --live khi muốn gửi chính bộ ảnh này cho vision provider đã cấu hình.
```

Phải có SHA-256 ảnh, group/split, điều kiện, hành động read/abstain và nguồn review. Validator chặn ảnh trùng, nhóm/biển rò development–test và nhãn gợi ý từ OCR. Báo exact identity, false accept, abstention, lỗi và latency P50/P95/max. Phần mềm chỉ xác minh metadata; người nộp chịu trách nhiệm tính độc lập của nhãn.

Các CSV `*_prefilled.csv` cũ là gợi ý cần review, không tự được xem là ground truth. `scripts/run_benchmark.py <predictions.csv>` chỉ tổng hợp dự đoán đã có; thiếu predictions sẽ báo lỗi, thiếu latency/nhãn sẽ báo chưa đo.

## Hồ sơ nộp và bảo vệ

- [Kiến trúc, trạng thái, sequence và quan hệ dữ liệu](ARCHITECTURE.md)
- [Phân tích FR01–FR03 với sáu sơ đồ BPMN As-Is và To-Be](docs/ITS_APPLICATION_REQUIREMENTS.md#functional-requirements)
- [Ma trận yêu cầu → code → test](docs/REQUIREMENTS_TRACEABILITY.md)
- [Cài lại, CI và ý nghĩa coverage](docs/TESTING_AND_REPRODUCIBILITY.md)
- [Protocol thực nghiệm OCR](docs/FIELD_BENCHMARK_PROTOCOL.md)
- [Kịch bản demo và câu hỏi bảo vệ](docs/DEFENSE_GUIDE.md)
- [Nguồn thư viện/model và đóng góp](docs/THIRD_PARTY_AND_CONTRIBUTIONS.md)
- [Quy tắc nghiệp vụ](docs/BUSINESS_RULES.md)

Các báo cáo có ngày tháng và `docs/archive` là lịch sử. Tài liệu kiến trúc hiện tại và kết quả chạy kèm hash là nguồn đánh giá bản nộp.

## Backup / giới hạn

`python scripts/bootstrap.py backup` dùng SQLite online backup, gồm WAL đã commit. Trước restore phải dừng server: `python scripts/bootstrap.py restore <archive.zip>`. Restore kiểm tra archive/SQLite, giữ bản `.before-restore-*`; `--dry-run` không thay dữ liệu. Không công khai archive chứa dữ liệu vận hành.

Hệ thống đã có RBAC, thu hồi phiên, transaction, đối soát idempotent và cơ chế phục hồi. Chưa có bằng chứng để khẳng định OCR đúng trong mọi hoàn cảnh, vận hành nhiều làn/máy hoặc phần cứng thật. Điểm học phần phụ thuộc rubric và khả năng giải thích của sinh viên; công cụ không tự cấp điểm 10.

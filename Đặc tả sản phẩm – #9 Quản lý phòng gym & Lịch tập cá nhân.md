# Đặc tả sản phẩm – #9 Quản lý phòng gym & Lịch tập cá nhân

Oct 15, 2026 · @Thai

## 1. Bối cảnh & mục tiêu

Phòng gym cần một hệ thống nội bộ để quản lý hội viên, bán gói tập, thu phí định kỳ và xếp lịch tập mà không bao giờ bị trùng lịch.

**Vấn đề hiện tại** (giả định: ghi sổ / bảng tính):

- Huấn luyện viên hoặc phòng tập bị đặt hai buổi cùng lúc; lớp nhóm bị nhận quá sĩ số.
- Không biết hội viên nào đang nợ phí, gói nào sắp hết hạn.
- Phòng đang sửa chữa vẫn được xếp lớp.

**Mục tiêu sản phẩm:**

1. Không có xung đột lịch nào lọt qua hệ thống — với huấn luyện viên, phòng tập và hội viên.
2. Mỗi kỳ thanh toán của mỗi gói có đúng một hóa đơn; biết ngay ai đã trả, ai quá hạn.
3. Quản lý có số liệu cơ bản: doanh thu, mức lấp đầy lớp, giờ dạy của huấn luyện viên.

## 2. Thuật ngữ

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| Hội viên | Người đã đăng ký tập tại phòng gym |
| Nhân viên | Người làm việc tại phòng gym: huấn luyện viên, kỹ thuật viên hoặc lễ tân. Một nhân viên cũng có thể là hội viên |
| Huấn luyện viên (HLV) | Nhân viên dạy lớp nhóm và/hoặc tập kèm 1-1 |
| Kỹ thuật viên | Nhân viên thực hiện bảo trì phòng tập |
| Gói tập | Sản phẩm bán cho hội viên, có giá và chu kỳ thanh toán (1, 3 hoặc 12 tháng) |
| Đăng ký gói | Việc một hội viên mua một gói tập, có ngày bắt đầu và trạng thái (đang hiệu lực / tạm dừng / đã kết thúc) |
| Kỳ thanh toán | Một chu kỳ của đăng ký gói cần thu tiền, ví dụ 01/11–30/11 |
| Hóa đơn | Khoản phải thu cho một kỳ thanh toán, có hạn thanh toán |
| Thanh toán | Một lần hội viên trả tiền cho hóa đơn; một hóa đơn có thể trả nhiều lần |
| Nợ phí | Hội viên có hóa đơn chưa trả đủ quá hạn 7 ngày |
| Buổi tập | Một khoảng thời gian cụ thể có HLV và phòng tập; gồm buổi lớp nhóm hoặc buổi PT |
| Buổi lớp nhóm | Buổi tập cho nhiều hội viên, có sĩ số tối đa (ví dụ Yoga tối thứ Ba) |
| Buổi PT | Buổi tập kèm 1-1 giữa một HLV và một hội viên |
| Ghi danh | Hội viên đăng ký tham gia một buổi lớp nhóm |
| Xung đột lịch | Hai buổi có thời gian chồng lên nhau và cùng dùng một HLV, một phòng hoặc một hội viên |
| Phiếu bảo trì | Ghi nhận một đợt bảo trì phòng tập: phòng, thời gian, kỹ thuật viên, nội dung, trạng thái |

## 3. Người dùng

Ba nhóm người dùng thao tác trực tiếp; hội viên không dùng hệ thống mà được lễ tân phục vụ.

| Người dùng | Cần làm gì | Được xem / sửa |
| --- | --- | --- |
| Quản lý | Thiết lập gói tập, phòng, nhân viên; theo dõi doanh thu và hiệu suất | Toàn bộ |
| Lễ tân | Đăng ký hội viên, bán gói, thu tiền, đặt lịch PT, ghi danh lớp, ghi phiếu bảo trì | Dữ liệu nghiệp vụ hằng ngày; không được xóa dữ liệu hay đổi giá gói |
| Huấn luyện viên | Xem lịch dạy của mình và danh sách học viên từng buổi | Chỉ xem lịch của mình; không xem thông tin thanh toán |

## 4. Phạm vi

Bản này là MVP cho một cơ sở gym, đủ để giải hai bài toán của đề: chống trùng lịch và thanh toán định kỳ.

**Trong phạm vi:** hội viên & nhân viên, gói tập, hóa đơn & thanh toán định kỳ, lịch lớp nhóm, lịch PT, bảo trì phòng tập, báo cáo cơ bản, phân quyền theo vai trò.

**Ngoài phạm vi:**

- Hội viên tự đặt lịch qua web/app
- Nhiều chi nhánh
- Thanh toán trực tuyến, hoàn tiền, khuyến mãi
- Quản lý từng thiết bị (chỉ quản lý ở mức phòng tập)
- Check-in ra vào, lịch làm việc và lương nhân viên
- Thông báo qua email/SMS

## 5. Tính năng & yêu cầu chức năng

Tám tính năng, nhóm theo hai mảng. Mỗi yêu cầu có mã FR để truy vết sang thiết kế và kiểm thử.

### Mảng A — Hội viên & Thanh toán

**F1. Quản lý hội viên & nhân viên** — *Là lễ tân, tôi muốn tạo hồ sơ hội viên nhanh để bán gói ngay tại quầy.*

- FR-01: Tạo, sửa, tra cứu hội viên theo tên, số điện thoại, email.
- FR-02: Quản lý tạo nhân viên và gán loại: HLV (kèm chuyên môn), kỹ thuật viên, lễ tân.
- FR-03: Một người có thể vừa là nhân viên vừa là hội viên mà không phải nhập lại thông tin cá nhân.

**F2. Gói tập & đăng ký gói** — *Là lễ tân, tôi muốn bán gói cho hội viên và biết gói đó còn hiệu lực đến khi nào.*

- FR-04: Quản lý tạo gói với tên, giá, chu kỳ thanh toán.
- FR-05: Lễ tân đăng ký gói cho hội viên; hệ thống tự tạo hóa đơn kỳ đầu tiên.
- FR-06: Tạm dừng hoặc kết thúc một đăng ký gói.

**F3. Hóa đơn & thanh toán định kỳ** — *Là quản lý, tôi muốn mỗi kỳ hệ thống tự lập hóa đơn và cho tôi biết ai đang nợ.*

- FR-07: Lập hóa đơn kỳ mới cho mọi đăng ký đến hạn bằng một thao tác; chạy lại không tạo hóa đơn trùng.
- FR-08: Ghi một hoặc nhiều lần thanh toán cho một hóa đơn (tiền mặt / chuyển khoản / thẻ).
- FR-09: Trạng thái hóa đơn tự cập nhật: Chưa thanh toán → Thanh toán một phần → Đã thanh toán; quá hạn thì Quá hạn.
- FR-10: Danh sách hội viên nợ phí kèm số tiền còn nợ và số ngày quá hạn.

### Mảng B — Lịch tập & Cơ sở vật chất

**F4. Lịch lớp nhóm** — *Là quản lý, tôi muốn xếp lớp cho HLV và phòng mà không lo trùng.*

- FR-11: Tạo buổi lớp với tên lớp, HLV, phòng, giờ bắt đầu – kết thúc, sĩ số tối đa.
- FR-12: Từ chối và báo rõ lý do khi buổi mới trùng giờ với HLV hoặc phòng đã có lịch.
- FR-13: Hủy buổi; buổi đã hủy giải phóng khung giờ đó.

**F5. Đặt lịch PT** — *Là lễ tân, tôi muốn đặt buổi 1-1 cho hội viên với HLV họ chọn.*

- FR-14: Đặt buổi PT gồm hội viên, HLV, phòng, thời gian.
- FR-15: Áp dụng cùng quy tắc chống trùng như FR-12, cộng thêm kiểm tra hội viên không bị trùng lịch.

**F6. Ghi danh lớp** — *Là lễ tân, tôi muốn ghi danh hội viên vào lớp và biết lớp còn chỗ không.*

- FR-16: Ghi danh / hủy ghi danh hội viên vào buổi lớp; hiển thị số chỗ còn lại.
- FR-17: Từ chối khi lớp đã đủ người, hội viên bị trùng lịch, không có gói hiệu lực hoặc đang nợ phí.

**F7. Bảo trì phòng tập** — *Là kỹ thuật viên / lễ tân, tôi muốn ghi lại đợt bảo trì để không ai xếp lớp vào phòng đang sửa.*

- FR-18: Tạo phiếu bảo trì gồm phòng, kỹ thuật viên, thời gian dự kiến, nội dung; cập nhật trạng thái (Đang làm / Hoàn thành).
- FR-19: Không cho xếp buổi tập vào phòng trong thời gian có phiếu bảo trì chưa hoàn thành.
- FR-20: Xem lịch sử bảo trì theo từng phòng.

### Chung

**F8. Xem lịch & báo cáo** — *Là quản lý, tôi muốn nắm tình hình kinh doanh và vận hành trong một màn hình.*

- FR-21: Lịch tuần theo HLV hoặc theo phòng; HLV chỉ thấy lịch của mình.
- FR-22: Báo cáo: doanh thu theo gói theo tháng, tỷ lệ lấp đầy lớp, giờ dạy của HLV, khung giờ đông nhất, hội viên sắp hết gói trong 7 ngày, phòng trống trong một khung giờ.

## 6. Quy tắc nghiệp vụ

Các quy tắc hệ thống phải luôn đảm bảo, bất kể ai thao tác.

| Mã | Quy tắc | Liên quan |
| --- | --- | --- |
| BR-01 | Email và số điện thoại của mỗi người là duy nhất | F1 |
| BR-02 | Một người có thể vừa là hội viên vừa là nhân viên | F1 |
| BR-03 | Mỗi nhân viên thuộc đúng một loại: HLV, kỹ thuật viên hoặc lễ tân | F1 |
| BR-04 | Gói tập có chu kỳ 1, 3 hoặc 12 tháng và giá lớn hơn 0 | F2 |
| BR-05 | Mỗi hội viên có tối đa một gói đang hiệu lực | F2 |
| BR-06 | Mỗi kỳ thanh toán của một đăng ký gói có đúng một hóa đơn | F3 |
| BR-07 | Số tiền hóa đơn giữ nguyên giá tại lúc lập, kể cả khi giá gói thay đổi sau đó | F3 |
| BR-08 | Tổng các lần thanh toán không vượt số tiền hóa đơn | F3 |
| BR-09 | Hóa đơn hạn thanh toán 7 ngày kể từ đầu kỳ; quá hạn mà chưa trả đủ thì hội viên bị xem là nợ phí | F3 |
| BR-10 | Một HLV không có hai buổi (lớp hoặc PT) chồng giờ | F4, F5 |
| BR-11 | Một phòng không có hai buổi chồng giờ | F4, F5 |
| BR-12 | Một hội viên không tham gia hai buổi chồng giờ | F5, F6 |
| BR-13 | Số người ghi danh không vượt sĩ số tối đa; sĩ số không vượt sức chứa của phòng | F4, F6 |
| BR-14 | Chỉ hội viên có gói hiệu lực và không nợ phí mới được đặt PT hoặc ghi danh lớp | F5, F6 |
| BR-15 | Không xếp buổi vào phòng trong thời gian phòng đang bảo trì | F4, F5, F7 |
| BR-16 | Mỗi buổi tập dài 30–120 phút | F4, F5 |
| BR-17 | Buổi đã hủy không tính vào kiểm tra trùng lịch | F4, F5 |

## 7. Yêu cầu phi chức năng

- **Toàn vẹn dữ liệu:** mọi quy tắc ở mục 6 được đảm bảo ngay cả khi dữ liệu được nhập không qua giao diện.
- **Phân quyền:** mỗi vai trò chỉ thấy và sửa đúng phần ở mục 3; HLV không xem được thông tin thanh toán.
- **Lịch sử:** không xóa hóa đơn, thanh toán hay phiếu bảo trì; chỉ đổi trạng thái.
- **Thông báo lỗi rõ ràng:** khi bị từ chối, người dùng thấy lý do bằng tiếng Việt (ví dụ “HLV Minh đã có lịch 18:00–19:00”).
- **Hiệu năng:** tra cứu lịch và báo cáo trả kết quả dưới 1 giây với khoảng 1 năm dữ liệu của một cơ sở (\~500 hội viên, \~5.000 buổi tập).
- **Ngôn ngữ & định dạng:** giao diện tiếng Việt, ngày dd/mm/yyyy, tiền VND, giờ theo múi Việt Nam.

## 8. Tiêu chí chấp nhận

Sản phẩm đạt khi các kịch bản sau chạy đúng trên dữ liệu mẫu:

- [ ] Đặt buổi PT cho HLV vào giờ HLV đó đang dạy lớp → bị từ chối, báo rõ buổi bị trùng.
- [ ] Tạo lớp tại phòng đã có lịch cùng giờ → bị từ chối; hủy buổi cũ rồi tạo lại → thành công.
- [ ] Ghi danh người thứ (sĩ số + 1) vào lớp → bị từ chối.
- [ ] Hội viên nợ phí hoặc hết gói đặt PT → bị từ chối.
- [ ] Tạo phiếu bảo trì cho phòng A rồi xếp lớp vào phòng A trong thời gian đó → bị từ chối.
- [ ] Lập hóa đơn kỳ mới hai lần liên tiếp → số hóa đơn không đổi ở lần hai.
- [ ] Trả hóa đơn làm hai lần → trạng thái chuyển Một phần → Đã thanh toán; trả vượt số tiền → bị từ chối.
- [ ] Đổi giá gói → hóa đơn cũ giữ nguyên số tiền.
- [ ] Đăng nhập vai trò HLV → thấy lịch của mình, không thấy hóa đơn.
- [ ] Các báo cáo ở FR-22 trả số liệu khớp với tính tay trên dữ liệu mẫu.

## 9. Câu hỏi mở

- [ ] Hạn thanh toán 7 ngày và ngưỡng nợ phí có phù hợp không, hay tách thành hai mốc (hạn trả / khóa đặt lịch)?
- [ ] Khi tạm dừng gói, có lùi ngày kết thúc và bỏ qua kỳ thanh toán không?
- [ ] Hủy buổi PT sát giờ có bị tính phí hoặc giới hạn không?
- [ ] Buổi PT có thu phí riêng hay đã bao gồm trong gói?
- [ ] Giảng viên có chấp nhận nhóm 2 người không (đề quy định nhóm 3)?

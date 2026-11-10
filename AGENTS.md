# Quy tắc dự án

- Làm theo `PLAN.md`; cập nhật trạng thái thật sau mỗi bước, không đánh dấu xong khi chưa có test.
- CI chạy `ruff check`, `ruff format --check`, `basedpyright`, `pytest`; mọi thay đổi phải qua cả bốn.
- Absolute import, typing hiện đại, hàm public có kiểu đầy đủ, hợp đồng dữ liệu bằng Pydantic. Không wildcard import.
- Logic nghiệp vụ thuần trong `services`, schema trong `models`, IO trong `adapters`, route trong `api`, luồng điều phối trong `workers`. Không tạo module tiện ích linh tinh.
- Không dùng `Any` trong code nghiệp vụ. Parse dữ liệu không tin cậy tại adapter.
- Không mutable default, không trả None im lặng khi lỗi, không bare except, không nuốt lỗi; giữ nguyên nguyên nhân lỗi (`raise ... from exc`).
- Log có cấu trúc; không log mật khẩu, token, câu hỏi gốc hay dữ liệu cá nhân.
- Cấu hình và bí mật chỉ lấy từ biến môi trường (`HYDRO_*`). Không commit `.env`.
- Bất biến an toàn (YC Giai đoạn 1): không kết nối SCADA/DCS/OT; connector chỉ đọc; mọi câu trả lời có trích dẫn đã kiểm bằng code hoặc là "không có thông tin"; phân quyền nằm trong truy vấn tìm kiếm; che dữ liệu cá nhân trước khi gửi mô hình.
- Comment trong code bằng tiếng Anh. Văn bản hiển thị cho người dùng bằng tiếng Việt.

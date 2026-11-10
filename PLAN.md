# Kế hoạch code: Hydro Assistant (Giai đoạn 1)

Cập nhật: 10/11/2026. Nguồn yêu cầu: "Tài liệu mô tả yêu cầu giải pháp Giai đoạn 1 – Chuyển đổi số và ứng dụng AI trong quản lý vận hành nhà máy thủy điện" (gọi tắt **YC**, số mục ghi theo tài liệu đó).

## 0. Phạm vi và nguyên tắc bất biến

Giai đoạn 1 gồm 3 phân hệ trên một nền tảng dùng chung:

| Phân hệ | Việc chính | Chỉ tiêu nghiệm thu (YC 3.2) |
|---|---|---|
| **01. Trợ lý tri thức vận hành – kỹ thuật** | Hỏi – đáp tiếng Việt trên kho tài liệu scan, trích dẫn tên tài liệu, số trang, đoạn gốc | Đúng ≥ 85% trên ≥ 100 câu; 100% có trích dẫn; < 1 phút; trả "không có thông tin" khi thiếu căn cứ |
| **02. Bảng điều hành và bản tin 6h30** | Hợp nhất sản lượng, mực nước, doanh thu, tiến độ sửa chữa; bản tin qua email và Zalo | Bản tin ổn định 4 tuần liên tục; sai lệch < 1% so với báo cáo thủ công; truy ngược từng chỉ tiêu tới nguồn |
| **03. Trợ lý HR – hành chính** | Hỏi – đáp quy chế, tra phép/công của chính mình, tạo phiếu yêu cầu | Đúng ≥ 70% câu thường gặp; 100% yêu cầu cần xử lý có phiếu; không lộ dữ liệu cá nhân |
| **Nền tảng dùng chung** | SSO + MFA, phân quyền, nhật ký kiểm toán, LLM Gateway, che dữ liệu cá nhân, đo KPI | 100% tài khoản MFA; 100% truy vấn và lượt gọi AI có nhật ký; không có kết nối tới vùng OT |

Những quy tắc sau phải được bảo đảm bằng code và test, không chỉ bằng quy ước:

1. **Không kết nối OT.** Không có client SCADA, DCS hay IEC 104 trong repo. CI có test chặn các thư viện giao thức công nghiệp như `pymodbus`, `c104` và `opcua`.
2. **Mọi connector chỉ đọc.** Mỗi connector dùng tài khoản chỉ đọc. Interface của connector không có phương thức ghi.
3. **AI chỉ khuyến nghị.** Mọi đầu ra đều có trích dẫn hoặc dữ liệu dẫn chứng. Nội dung do AI tạo được ghi nhãn "Nội dung do AI tổng hợp".
4. **Không có căn cứ thì không trả lời.** Câu trả lời không qua được kiểm tra trích dẫn sẽ thành "Không có thông tin trong tài liệu được phép truy cập".
5. **Phân quyền áp dụng ngay ở tầng tìm kiếm** (YC 6.5.1 mục 9). Kết quả tìm kiếm không bị lọc lại sau khi đã lấy về.
6. **Dữ liệu cá nhân được che trước khi gửi tới mô hình.** Mô hình đặt ngoài Việt Nam chỉ nhận tài liệu đã được phân loại cho phép.
7. **Mọi truy vấn và lượt gọi mô hình đều được ghi nhật ký.** Nhật ký chỉ được ghi thêm, không sửa được.

## 1. Quyết định kỹ thuật

Nguyên tắc chọn công cụ: dùng dự án mã nguồn mở đã chín cho các phần hạ tầng, chỉ tự viết phần nghiệp vụ. Ngăn xếp bám theo YC 5.3 nhưng rút gọn số thành phần cho PoC.

| Hạng mục | Chọn | Lý do và ghi chú |
|---|---|---|
| Ngôn ngữ backend | Python 3.12, FastAPI, Pydantic v2, `uv` | Đúng YC 5.3 |
| CSDL quan hệ | PostgreSQL 16, Row-Level Security | YC 6.4: phân quyền mức bản ghi; tách đơn vị bằng `tenant_id` |
| Tìm kiếm | Qdrant: vector dense + sparse (BM25), hợp nhất RRF | YC 6.5.1: tìm kiếm lai vector + BM25 + RRF. Lọc quyền bằng payload filter ngay trong truy vấn |
| Tách từ tiếng Việt cho BM25 | `underthesea` hoặc `pyvi` | Không tách từ thì BM25 tiếng Việt kém. Đo cả hai trên bộ câu hỏi |
| Embedding | `BAAI/bge-m3` tự host (dense + sparse, đa ngôn ngữ) | Chạy trong nước, không gửi tài liệu ra ngoài. Đo thêm phương án khác ở tuần 2 |
| Reranker | `bge-reranker-v2-m3` tự host | Tăng hạng 1 cho câu mơ hồ |
| LLM Gateway | LiteLLM Proxy | Đa nhà cung cấp, đổi mô hình không sửa app, có giới hạn tần suất, ngân sách và nhật ký (YC 6.4 mục 4) |
| Quan sát AI | Langfuse tự host | Đúng YC 5.3; lưu trace từng lượt gọi |
| Hàng đợi, lịch | Redis + Celery (worker, beat) | Nạp tài liệu chạy nền; bản tin 6h30 theo múi giờ `Asia/Ho_Chi_Minh` |
| Lưu tệp | MinIO (S3) | Bản gốc, ảnh trang, kết quả OCR; bật mã hóa khi lưu |
| OCR / bóc tách | Thử cả PaddleOCR-VL tự host và một OCR thương mại trên mẫu thật ở tuần 1–2, rồi chọn | YC 6.5.1 mục 2. Bài học từ dự án power-plant: OCR cả trang một lượt, giữ bảng và tọa độ |
| Xác thực | Keycloak (OIDC, MFA, kết nối AD/LDAP hiện có) | Không tự viết SSO và MFA |
| Che dữ liệu cá nhân | Microsoft Presidio + bộ nhận dạng tiếng Việt (CCCD, số điện thoại, email, mã nhân viên, tên người) | YC 10.7 |
| Frontend | Next.js (App Router), TypeScript, Tailwind, ECharts | Web đáp ứng di động, giao diện tiếng Việt |
| Kênh | SMTP; Zalo Official Account API | Hai chiều cho hỏi – đáp, một chiều cho bản tin |
| Kết xuất | WeasyPrint (PDF), openpyxl (Excel) | YC 6.5.2 mục 6 |
| Triển khai | Docker Compose cho môi trường dev và PoC; Helm sau khi chốt đám mây | Đám mây đặt tại Việt Nam, có ISO 27001 |
| Chất lượng code | Ruff, basedpyright (strict), pytest, pre-commit; Biome hoặc ESLint cho web | Giống quy tắc repo power-plant |

**Agent.** Mỗi Agent (Knowledge, Briefing, HR) là một service có công cụ chỉ đọc, viết thẳng bằng code thay vì dùng framework agent nặng. Chỉ dùng LangGraph nếu thật sự cần luồng nhiều bước. Các công cụ dữ liệu được mở qua FastMCP để giai đoạn sau thêm nguồn mà không sửa lõi (YC 5.2).

## 2. Cấu trúc repo

```
hydro-assistant/
├── PLAN.md  AGENTS.md  README.md
├── pyproject.toml            # uv workspace, ruff, basedpyright, pytest
├── docker-compose.yml        # postgres, qdrant, redis, minio, keycloak, litellm, langfuse
├── backend/src/hydro/
│   ├── config.py             # pydantic-settings, mọi bí mật lấy từ biến môi trường
│   ├── models/               # schema Pydantic (hợp đồng dữ liệu)
│   ├── services/             # logic nghiệp vụ thuần, không làm IO
│   │   ├── knowledge/        # phân đoạn, truy hồi, dựng câu trả lời, kiểm tra trích dẫn
│   │   ├── briefing/         # tính chỉ tiêu, so kế hoạch, phát hiện bất thường, soạn bản tin
│   │   ├── hr/               # quy tắc trả lời HR, phân loại yêu cầu, chuyển người thật
│   │   ├── tickets/          # vòng đời phiếu yêu cầu
│   │   └── guard/            # che dữ liệu cá nhân, kiểm soát vào – ra AI, chống prompt injection
│   ├── adapters/             # IO: postgres, qdrant, minio, ocr, llm, keycloak, smtp, zalo
│   │   └── connectors/       # chỉ đọc: documents, attendance, operations, hydrology
│   ├── agents/               # knowledge, briefing, hr: điều phối service + công cụ
│   ├── api/                  # route FastAPI: chat, documents, dashboard, tickets, admin
│   ├── workers/              # tác vụ Celery: nạp tài liệu, bản tin, đồng bộ
│   └── audit/                # nhật ký kiểm toán chỉ ghi thêm, chuỗi băm
├── backend/migrations/       # Alembic, bao gồm chính sách RLS
├── web/                      # Next.js: chat, thư viện tài liệu, dashboard, phiếu, quản trị
├── eval/                     # bộ câu hỏi nghiệm thu, chấm điểm, báo cáo
├── tests/
└── docs/                     # thiết kế, hồ sơ ATTT, DPIA, hướng dẫn
```

## 3. Mô hình dữ liệu chính

Mọi bảng đều có `tenant_id`, `created_at`, `created_by` và chịu RLS.

- **Tài liệu:**
  - `documents`: tiêu đề, nhóm tài liệu, mức phân loại (nạp / che rồi nạp / không nạp), trạng thái phê duyệt, phiên bản, `sha256`;
  - `document_versions`: mỗi lần thay thế là một phiên bản mới; phiên bản bị thu hồi phải bị xóa khỏi chỉ mục;
  - `pages`: số trang in, số trang vật lý, ảnh, chữ OCR, độ tin cậy;
  - `sections`: cây mục (cha, cấp, trang đầu và trang cuối);
  - `chunks`: đoạn văn, đường dẫn mục, trang, khóa trên Qdrant.
- **Quyền:** `roles` (trực ca, kỹ thuật, lãnh đạo, hành chính, quản trị); `document_groups`; `group_grants` (vai trò ↔ nhóm tài liệu). Quyền của người dùng được đưa vào payload filter của Qdrant.
- **Điều hành:**
  - `metric_definitions`: mã, tên, đơn vị, công thức, nguồn;
  - `metric_values`: giá trị, kỳ, nguồn gốc gồm tệp, sheet, ô hoặc truy vấn, và thời điểm nạp;
  - `plans`: kế hoạch, Qc;
  - `repair_tasks`;
  - `briefings`: nội dung, người nhận, trạng thái gửi, kênh.
- **HR:** `policies` (đi qua luồng tài liệu); `attendance_cache` (chỉ kết quả chấm công, có thời hạn lưu, không có dữ liệu sinh trắc); `tickets` (loại, bộ phận, người phụ trách, hạn, trạng thái, lịch sử).
- **Kiểm toán và đo lường:**
  - `audit_events`: ai, làm gì, tài nguyên nào, băm của sự kiện trước; chỉ được INSERT;
  - `llm_calls`: mô hình, số token, chi phí, độ trễ, trace id, đã che dữ liệu cá nhân hay chưa;
  - `qa_feedback`;
  - `kpi_daily`.

## 4. Thiết kế từng phân hệ

### 4.1 Phân hệ 01: trợ lý tri thức

**Luồng nạp:**
1. Tải lên hoặc đồng bộ thư mục, quét mã độc.
2. Người quản trị phân loại và phê duyệt. Chỉ tài liệu đã duyệt mới được xử lý tiếp.
3. Tách trang và OCR cả trang, giữ bảng và tọa độ.
4. Dựng cây mục:
   - dùng bookmark nếu có;
   - nếu không, ghép mục lục in với thân bài;
   - nếu vẫn không được, dùng tiêu đề đánh số chắc chắn;
   - mục không chắc chắn để trống, không đoán.
5. Cắt đoạn theo trang và mục. Đầu mỗi đoạn có "tên tài liệu › đường dẫn mục".
6. Tính embedding dense và sparse, ghi vào Qdrant kèm payload gồm nhóm tài liệu, phiên bản và trang.

**Luồng hỏi:**
1. Xác thực người dùng.
2. Che dữ liệu cá nhân trong câu hỏi.
3. Viết lại câu hỏi và mở rộng từ khóa (tên thiết bị, mã thiết bị theo danh mục dùng chung YC 7.2).
4. Tìm kiếm lai có lọc quyền.
5. Rerank, rồi lấy trang đầy đủ và thêm trang ±1 với câu hỏi về quy trình hoặc bảng.
6. LLM trả lời, chỉ dùng ngữ cảnh đã cấp, đầu ra có cấu trúc gồm từng ý và mã trích dẫn.
7. **Kiểm tra trích dẫn bằng code:** mã trích dẫn phải nằm trong ngữ cảnh, và đoạn gốc phải khớp chữ trên trang. Không đạt thì trả "không có thông tin".
8. Ghi nhật ký và trả kết quả kèm link mở đúng trang PDF có tô sáng.

**Bài học mang từ power-plant:**
- tài liệu nhà máy có nhiều thiết bị giống nhau, nên phải đưa tên tài liệu hoặc tên thiết bị vào đoạn;
- trang ±1 thường đủ cho câu cần cả mục;
- chỉ tin cây mục khi có hai nguồn đồng ý;
- đo bằng bộ câu hỏi, không đo bằng cảm giác.

### 4.2 Phân hệ 02: bảng điều hành và bản tin

- **Connector số liệu:**
  - nạp báo cáo ca và báo cáo ngày theo biểu mẫu chuẩn (Excel/CSV hoặc DB/API chốt khi khảo sát);
  - kiểm tra lược đồ bằng Pydantic;
  - mỗi giá trị lưu nguồn gốc tới tận ô;
  - tệp sai biểu mẫu bị từ chối và báo đầu mối, không đoán giá trị.
- **Tính toán xác định bằng code:** sản lượng so với kế hoạch và Qc, mực nước hồ, doanh thu lũy kế, tình trạng hai tổ máy, tiến độ sửa chữa. Mọi con số do code tính, không do LLM tính.
- **Phát hiện bất thường:** quy tắc ngưỡng và sai lệch so với kế hoạch, cấu hình được.
- **Vai trò của LLM:** chỉ viết phần nhận xét ngắn từ các con số đã tính, có ghi nhãn AI. Mọi con số trong nhận xét phải khớp số đã tính, có test kiểm tra.
- **Bản tin 6h30:**
  - Celery beat chạy lúc 6h30;
  - không đủ số liệu thì vẫn gửi và ghi rõ chỉ tiêu nào thiếu nguồn, không gửi số cũ như số mới;
  - gửi qua email và Zalo theo danh sách người nhận đã duyệt;
  - ghi trạng thái từng lần gửi;
  - lỗi gửi thì cảnh báo quản trị;
  - có màn hình theo dõi 4 tuần liên tục.
- **Dashboard:** thẻ chỉ tiêu, biểu đồ, bấm vào chỉ tiêu thấy nguồn gốc, kết xuất PDF và Excel, phân quyền xem theo vai trò.
- **Đối chiếu < 1%:** công cụ so số trên hệ thống với báo cáo thủ công cùng kỳ, xuất báo cáo sai lệch.

### 4.3 Phân hệ 03: trợ lý HR

- **Hỏi – đáp quy chế:** dùng cùng luồng tri thức, nhưng với nhóm tài liệu HR do Phòng TCHC phê duyệt.
- **Câu hỏi cá nhân** ("tôi còn bao nhiêu ngày phép?"):
  - công cụ `get_my_attendance` lấy mã nhân viên từ token đăng nhập, **không bao giờ lấy từ nội dung câu hỏi hay từ LLM**;
  - RLS bảo đảm mỗi người chỉ thấy dữ liệu của mình;
  - số liệu được trả bằng mẫu câu; tốt nhất không gửi số liệu cá nhân cho LLM.
- **Phiếu yêu cầu:**
  - phân loại ý định tạo phiếu;
  - người dùng xác nhận trước khi tạo;
  - chuyển đúng bộ phận theo bảng định tuyến;
  - theo dõi hạn xử lý.
- **Chuyển người thật:** câu nhạy cảm hoặc ngoài phạm vi (kỷ luật, lương thưởng cá nhân, khiếu nại) tạo phiếu cho cán bộ TCHC. AI không kết luận về quyền lợi của người lao động.
- **Thứ tự:** chỉ bật với người dùng thật sau khi hoàn thành DPIA (YC 9.2).

### 4.4 Nền tảng dùng chung

- **Keycloak:** realm riêng cho từng đơn vị, MFA bắt buộc, khóa tài khoản sau 5 lần sai, đồng bộ AD/LDAP.
- **Middleware:** gắn `tenant_id` và `user_id` vào phiên Postgres (`SET app.user_id`) để RLS có hiệu lực.
- **Kiểm soát vào – ra AI:**
  - che dữ liệu cá nhân;
  - đánh dấu nội dung tài liệu là dữ liệu không tin cậy, đặt trong khối riêng, tách khỏi chỉ dẫn hệ thống;
  - Agent không có công cụ ghi hay gửi ra ngoài;
  - giới hạn tần suất và ngân sách theo người dùng tại LiteLLM.
- **Nhật ký kiểm toán:**
  - bảng chỉ cho INSERT, mỗi bản ghi giữ băm của bản ghi trước;
  - không ghi mật khẩu hay token;
  - không ghi toàn văn dữ liệu cá nhân, chỉ ghi bản đã che và mã tham chiếu.
- **KPI:** lượt tra cứu, thời gian phản hồi, tỷ lệ đúng (từ đánh giá và phản hồi người dùng), người dùng hoạt động hằng tuần, số câu HR tự xử lý.

## 5. Đánh giá chất lượng (làm từ tuần đầu, không để cuối)

- `eval/` chứa các bộ câu hỏi:
  - bộ kỹ thuật (≥ 100 câu, YC 7.2) và bộ HR (≥ 50 câu), do Chủ đầu tư soạn;
  - mỗi câu có đáp án, tài liệu và trang căn cứ;
  - thêm câu **không có trong tài liệu** để đo khả năng trả "không có thông tin".
- **Chấm tự động:**
  - truy hồi: đúng trang trong top k;
  - trích dẫn: tên tài liệu và trang đúng, đoạn gốc khớp;
  - từ chối đúng khi không có căn cứ;
  - độ trễ.
- **Chấm nội dung:** LLM làm giám khảo, có người kiểm lại một mẫu, xuất báo cáo theo mẫu nghiệm thu.
- **Bộ câu nhỏ cố định chạy trong CI** (khoảng 20 câu) để phát hiện tụt chất lượng. Bộ đầy đủ chạy theo yêu cầu, có ghi số lượt gọi và chi phí trước khi chạy.
- **Test an ninh AI:** tài liệu chứa lệnh ẩn, câu hỏi đòi dữ liệu người khác, câu hỏi về tài liệu thuộc nhóm không được cấp quyền.

## 6. Lộ trình code

Mốc thời gian theo YC 9: PoC 02/11–25/12/2026, Cổng 1 cuối tháng 12, nghiệm thu cuối tháng 3/2027.

| Mốc | Tuần | Việc code | Xong khi |
|---|---|---|---|
| **M0. Khung dự án** | 1 | Repo, `uv`, Ruff, basedpyright, pytest, pre-commit, CI; Docker Compose; config; Alembic; Keycloak đăng nhập; bảng kiểm toán; LiteLLM + Langfuse | `docker compose up` chạy được; đăng nhập có MFA; một lượt gọi LLM có trace và nhật ký |
| **M1. Nạp tài liệu** | 2–3 | Upload, quét mã độc, phân loại, phê duyệt, phiên bản; OCR (so sánh 2 phương án trên ~50 trang thật); cây mục; cắt đoạn; chỉ mục Qdrant; thu hồi tài liệu | Nạp được mẫu tài liệu thật; có báo cáo tỷ lệ trang đọc được; thu hồi xóa sạch chỉ mục |
| **M2. Hỏi – đáp có trích dẫn** | 3–5 | Tìm kiếm lai có lọc quyền, rerank, trả lời có cấu trúc, kiểm tra trích dẫn, "không có thông tin"; UI chat có xem trang PDF; khung `eval/` | Bộ câu thử ≥ 85% nội bộ; 100% có trích dẫn; p95 < 30 giây |
| **M3. Dashboard và bản tin** | 3–6 | Connector báo cáo ca/ngày; định nghĩa chỉ tiêu; tính toán và nguồn gốc; dashboard; bản tin 6h30 qua email và Zalo; PDF/Excel; công cụ đối chiếu | Bản tin tự chạy hằng ngày; đối chiếu < 1% trên dữ liệu mẫu |
| **M4. Dùng thử** | 6–7 | Phản hồi trong UI (đúng/sai, ghi chú); trang KPI; sửa lỗi theo phản hồi; tăng cứng ATTT (WAF, rate limit, rà quét phụ thuộc, SBOM) | Trưởng ca dùng thật; có báo cáo chấm điểm |
| **M5. Nghiệm thu PoC (Cổng 1)** | 8 | Chạy bộ nghiệm thu đầy đủ; báo cáo; sửa lỗ hổng cao sau pentest | Đạt tiêu chí Cổng 1 (YC 9.4) |
| **M6. HR** | T1–T2/2027 | Connector chấm công chỉ đọc; công cụ dữ liệu cá nhân; phiếu yêu cầu và định tuyến; chuyển người thật; kênh Zalo hai chiều; test truy cập chéo | ≥ 70% bộ HR; test phân quyền không lộ dữ liệu; DPIA xong |
| **M7. Mở rộng và nghiệm thu GĐ1** | T2–T3/2027 | Nạp toàn kho (20–30 nghìn trang); tối ưu hiệu năng; sao lưu và thử khôi phục; tài liệu quản trị; pentest toàn hệ thống | Đạt tiêu chí nghiệm thu (YC 9.4) |

### Trạng thái (10/11/2026)

**M0 đã làm:**
- [x] Repo, `uv`, Ruff, basedpyright, pytest, CI (`.github/workflows/ci.yml`).
- [x] `compose.yaml`: postgres, qdrant, redis, minio, keycloak.
- [x] Config đọc từ `HYDRO_*`.
- [x] Xác thực OIDC (Keycloak JWT) và quyền theo vai trò ↔ nhóm tài liệu.
- [x] Service chuỗi băm kiểm toán.
- [x] Che dữ liệu cá nhân tiếng Việt.
- [x] Test chặn thư viện giao thức OT.

**M0 còn lại:**
- [ ] Postgres + Alembic + RLS.
- [ ] Ghi nhật ký kiểm toán vào DB.
- [ ] Dựng LiteLLM và Langfuse trong compose.

**M1/M2 đã có lõi:**
- [x] Đọc PDF có lớp chữ và bookmark → cây mục.
- [x] Cắt đoạn theo trang, có đường dẫn mục.
- [x] Tìm kiếm lai Qdrant (dense + từ khóa tiếng Việt kiểu BM25, hợp nhất RRF), lọc quyền trong truy vấn.
- [x] Thu hồi tài liệu.
- [x] Trả lời qua gateway với JSON schema.
- [x] Kiểm tra trích dẫn bằng code.
- [x] API `/api/knowledge/ask`, CLI `ingest`.
- 38 test, chưa chạy với dịch vụ thật.

**M1/M2 còn lại:**
- [ ] OCR cho trang scan.
- [ ] Upload, phê duyệt và phiên bản trong DB.
- [ ] Reranker.
- [ ] Trang ±1.
- [ ] Khung `eval/`.
- [ ] UI chat.

## 7. Việc cần chốt với Chủ đầu tư trước khi code sâu (tuần 1–2)

1. Mẫu tài liệu thật (khoảng 50–100 trang, đủ loại: quy trình, sơ đồ, bảng, lý lịch thiết bị) để chọn OCR.
2. Biểu mẫu báo cáo ca, báo cáo ngày và kinh doanh; danh mục chỉ tiêu; đầu mối cung cấp số liệu hằng ngày.
3. Hệ thống chấm công: hãng, cách truy cập (DB view hay API), trường dữ liệu.
4. Hệ thống thư mục người dùng (AD/LDAP?) để làm SSO.
5. Tài khoản Zalo OA; máy chủ gửi email.
6. Nhà cung cấp đám mây trong nước; mô hình LLM được phép dùng (trong nước hay nước ngoài, cho loại dữ liệu nào).
7. Danh mục mã thiết bị, đơn vị đo, chỉ tiêu dùng chung.

## 8. Rủi ro kỹ thuật và cách xử lý

| Rủi ro | Cách xử lý trong code |
|---|---|
| Scan chất lượng thấp, tiếng Việt mất dấu | So sánh OCR sớm; báo cáo trang có độ tin cậy thấp; đánh dấu tài liệu cần quét lại |
| Trả lời sai trình tự xử lý sự cố | Kiểm tra trích dẫn bằng code; trả nguyên văn các bước từ tài liệu; hiển thị trang gốc |
| Lộ dữ liệu cá nhân hoặc tài liệu hạn chế | RLS + filter tại Qdrant; test truy cập chéo trong CI; che dữ liệu trước LLM |
| Prompt injection trong tài liệu | Tách vai trò chỉ dẫn và dữ liệu; Agent không có công cụ ghi; bộ test tấn công |
| Số liệu dashboard lệch | Tính bằng code; lưu nguồn gốc tới ô; công cụ đối chiếu chạy hằng ngày |
| Chi phí LLM tăng | Ngân sách và giới hạn tại LiteLLM; cache embedding; ghi chi phí mỗi lượt |

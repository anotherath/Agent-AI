# Domain dự án và hội thoại

[Phạm vi sản phẩm](./idea.md) · [Kiến trúc dự án](../architecture/architecture.md) · [Graph chat](../architecture/agent/agent-architecture.md)

## Dữ liệu hiện hành

| Bảng | Vai trò |
|---|---|
| `users`, `auth_identities` | Tài khoản ứng dụng và định danh Google |
| `sessions`, `oauth_transactions` | Phiên đăng nhập bằng token cookie dạng opaque và giao dịch OAuth one-time cho state, nonce và PKCE |
| `projects` | Workspace riêng của tài khoản, có `name`, `description`, `persona`, `icon`, `memory_md`. Persona và memory hiện là metadata của project. |
| `chat_sessions` | Session chính và nhánh fork, kèm project, pin, thời gian đọc và trạng thái của lượt đang chạy |
| `messages` | Nội dung, role, `parent_message_id`, metadata JSONB và context snapshot của tin nhắn |
| `chat_runs`, `chat_run_events` | Quyền chạy, lease và lịch sử SSE đánh số theo từng lượt |
| `chat_browser_contexts`, `chat_context_receipts` | Ngữ cảnh theo session và trình duyệt, cùng mã update đã xử lý |

[SQLAlchemy models](../../app/db/models/) · [Alembic migrations](../../app/db/migrations/versions/)

## Session và message

- Project là tùy chọn khi tạo session chính. Sau khi gắn, liên kết project được giữ cố định. Xóa project còn session trả `409`.
- Fork thực hiện một cấp từ session chính và kế thừa owner cùng project. Lịch sử của subsession được ghép từ đầu session chính đến message tại điểm fork, rồi nối với message của nhánh. Nội dung của parent được đọc tại lúc ghép context.
- Mỗi user có tối đa ba session ghim, tính chung main và sub. Danh sách main ưu tiên session ghim theo `pinned_at`, rồi sắp theo `last_message_at` hoặc `updated_at` khi chưa có message.
- `has_unread` dùng `last_message_at` so với `last_read_at`. Hoạt động nhắn tin ở nhánh cập nhật cả mốc hoạt động của main. `last_read_at` cập nhật qua API đánh dấu đã đọc.
- Regenerate dùng lại user message đích, mặc định là user message mới nhất của session. Server tạo lượt chạy mới từ lịch sử trước tin đó. Nếu request để trống `model`, backend thử model hợp lệ trong metadata tin nhắn rồi dùng mặc định catalog.
- Edit trên main sửa tại chỗ khi user message đích là message cuối. Với message cũ hơn, API fork tại điểm đó và lưu nội dung mới trên nhánh. Hỏi từ đoạn chọn có thể gửi tới main hoặc subsession. Khi đang ở nhánh, chọn subsession tiếp tục trên nhánh hiện tại.

[Service session](../../app/services/chat_sessions.py) · [Service message](../../app/services/messages.py) · [Nạp lịch sử cho lượt](../../app/services/chat_runs.py)

## API HTTP

Các đường dẫn dưới đây tương đối với `/api/v1`. Health và hai endpoint Google OAuth là đường vào công khai; project, chat và catalog yêu cầu phiên cookie hợp lệ.

| Method | Path | Hành vi |
|---|---|---|
| GET | `/health` | Ping PostgreSQL và trả tình trạng kết nối |
| GET | `/auth/google/login`, `/auth/google/callback` | Bắt đầu OAuth và xử lý callback để cấp session cookie |
| GET / POST | `/auth/me` / `/auth/logout` | Đọc user hiện tại, hoặc thu hồi phiên và xóa cookie |
| GET | `/models` | Trả `items` và ID mặc định. `available` biểu thị model có khóa cấu hình. |
| GET / POST | `/projects` | Liệt kê hoặc tạo project |
| GET / PATCH / DELETE | `/projects/{project_id}` | Đọc, sửa hoặc xóa project của user |

### Session

| Method | Path | Hành vi |
|---|---|---|
| GET / POST | `/chat/sessions` | Phân trang main sessions hoặc tạo main. Danh sách hỗ trợ `project_id`, `limit`, `offset`. |
| GET | `/chat/sessions/search` | Tìm bằng `q` với `scope=all\|title\|messages`, lọc project và phân trang |
| GET / PATCH / DELETE | `/chat/sessions/{session_id}` | Đọc chi tiết, đổi title hoặc xóa. Xem giới hạn khi xóa main đã có nhánh bên dưới. |
| POST | `/chat/sessions/{session_id}/read` | Cập nhật mốc đã đọc |
| POST / DELETE | `/chat/sessions/{session_id}/pin` | Ghim hoặc bỏ ghim |
| GET | `/chat/sessions/{session_id}/subsessions` | Liệt kê nhánh con của main |
| POST | `/chat/sessions/{session_id}/fork` | Fork từ main với `forked_from_message_id`; nhánh bắt đầu với title trống để có thể tự đặt tên |
| GET / PATCH | `/chat/context-preferences` | Đọc hoặc cập nhật `location_enabled` cho tài khoản |

Danh sách và tìm kiếm trả `items`, `limit`, `offset`, `has_more` và `total` ước lượng. Kết quả tìm kiếm có `match_in`, `snippet` và `message_id` khi khớp nội dung. Session trả `run_status`, `active_run_id`, các mốc đọc và `has_unread`.

**Giới hạn khi xóa main đã có nhánh.** Qua luồng xóa hiện tại, SQLAlchemy có thể đặt `parent_session_id` của subsession thành `NULL` trước khi PostgreSQL thực hiện cascade. Ca này vi phạm ràng buộc `ck_chat_sessions_main_or_sub` và giao dịch xóa thất bại. [Service xóa session](../../app/services/chat_sessions.py#L232) · [Quan hệ main/sub](../../app/db/models/chat_session.py)

### Messages và lượt chat

| Method | Path | Hành vi |
|---|---|---|
| GET | `/chat/sessions/{session_id}/messages` | Đọc message thuộc session |
| GET | `/chat/sessions/{session_id}/context` | Đọc lịch sử đã ghép, gồm prefix của main đối với nhánh |
| POST | `/chat/sessions/{session_id}/messages` | Gửi `content`, tùy chọn `model`, và mở SSE. `file_ids` là trường dự phòng. |
| POST | `/chat/sessions/{session_id}/regenerate` | Chạy lại từ user message đã có; nhận `user_message_id` và `model` tùy chọn |
| POST | `/chat/sessions/{session_id}/messages/{message_id}/edit` | Sửa user message trên main với `content` và tùy chọn `model`, rồi stream kết quả |
| POST | `/chat/sessions/{session_id}/ask-from-selection` | Gửi `message_id`, `selected_text`, `question`, `target=main\|subsession` và tùy chọn `model`, rồi stream kết quả |
| GET | `/chat/sessions/{session_id}/runs/{run_id}/stream` | Nối lại SSE bằng `Last-Event-ID` |

Giá trị `model` là catalog ID dạng `provider:model_id`. API trả HTTP `400` cho ID lạ và `503` với `model_unavailable` khi thiếu khóa của model chat. Mỗi session chỉ có một lượt đang chạy; lượt mới cạnh tranh trả `409`. [Router chat](../../app/api/v1/chat.py) · [Request schema](../../app/schemas/chat.py) · [Catalog](../../config/llm_providers.yaml)

## Streaming và lưu lượt

Backend chạy agent trong task nền riêng với kết nối SSE. Khi client ngắt kết nối, task giữ quyền chạy trong tiến trình đã nhận lượt. PostgreSQL lưu lease 30 giây, được gia hạn mỗi 5 giây. Lượt hết lease kết thúc với mã `run_interrupted`. Lượt đã xong có thể replay trong 10 phút. [Service lượt chạy](../../app/services/chat_runs.py) · [Kho sự kiện](../../app/services/chat_run_store.py)

Sự kiện lưu trữ có `id` tăng dần theo lượt, tên `event` và `data` JSON. Reconnect phát tiếp sau ID đã nhận.

| Event | Dữ liệu chính |
|---|---|
| `run_started` | `run_id`, `session_id`, `user_message_id`, `chat_context` và `context_ack` khi có |
| `step_started`, `step_delta`, `step_finished` | Tiến độ theo `step_id`; kết thúc bước kèm trạng thái và có thể có `tool_outcomes` |
| `message_delta` | `delta` của câu trả lời đang sinh |
| `session_updated` | `session_id` và title tự sinh khi được lưu |
| `message_completed` | `assistant_message_id` và `content` của tin nhắn đã lưu |
| `error` | `code`, `detail` và `run_id` |
| `done` | `run_id`, `status=ok\|error` |

Các nhóm tiến độ đang phát gồm `route`, `tool`, `plan` và `generate`. Khi thành công, một giao dịch lưu message assistant với `parent_message_id` trỏ đến user message, `metadata.run_id`, `metadata.steps`, `metadata.model`, và các event kết thúc. Khi lỗi, giao dịch kết thúc ghi `error` và `done`; user message đã lưu vẫn được giữ.

## Ngữ cảnh thời gian và vị trí

Các request tạo session và chạy chat có thể gửi `browser_context_id` và `context_update`. Update có `update_id` để backend nhận diện bản gửi lại, kèm múi giờ IANA, vị trí trình duyệt hoặc trạng thái cho phép vị trí. Nếu được bật, backend dùng vị trí trình duyệt đã chuẩn hóa khi còn mới, sau đó thử tra thành phố từ IP. Regenerate dùng snapshot của user message, xét lại quyền vị trí hiện tại. [Schema ngữ cảnh](../../app/schemas/chat_context.py) · [Service ngữ cảnh](../../app/services/chat_context.py) · [Dữ liệu vị trí](../../README.md)

## Phần thiết kế mở rộng

Take Note dự kiến là ghi chú riêng của session chính. Luồng file dự kiến lưu object lên R2 và cho phép người dùng đưa tài liệu vào RAG theo project. Các bảng note/file, upload HTTP và tích hợp Qdrant thuộc phạm vi thiết kế. Repo hiện cung cấp converter file cục bộ. [Ý tưởng sản phẩm](./idea.md) · [Pipeline tài liệu](../architecture/rag/ingest-pipeline.md)

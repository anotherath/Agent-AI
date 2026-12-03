# Spec rà soát và ổn định agent

Agent đã có cấu trúc phù hợp cho chat có công cụ. Ba nhánh định tuyến, catalog model và cơ chế thực thi kế hoạch là nền tảng có thể giữ lại. P0 về đầu vào calculator và bốn mục P1 về độ ổn định lượt chat đã được xử lý. P2 tập trung vào ngân sách theo lượt, context, kiểu dữ liệu nghiệm toán và vận hành nhiều worker.

Phạm vi gồm `agent/`, cấu hình model và phần FastAPI gọi agent, stream kết quả, lưu lượt chat. **P0** chặn triển khai với đầu vào không tin cậy. **P1** ảnh hưởng trực tiếp đến độ ổn định và cần có trong đợt sửa đầu. **P2** là chất lượng, hiệu năng và khả năng mở rộng.

## Phần đang ổn

| Phần | Hành vi có thể giữ lại |
| --- | --- |
| LangGraph | Tách rõ `direct`, `single_tool` và `multi_plan`. Nhánh nhiều bước có review và giới hạn vòng review. Jev có thể nhường quyết định cho LLM khi thiếu cấu hình hoặc độ tin cậy thấp. [Graph](../../../agent/graph.py#L70) · [Routing](../../../agent/routing/decision.py#L30) |
| Tool và plan | Tool dùng schema Pydantic, tên tool đối chiếu registry, `no_tool` dành cho nhánh một tool. Plan chạy tuần tự, tham chiếu `$stepN.path` giữ kiểu dữ liệu với tham chiếu nguyên trường, có sửa lỗi từng bước. [Registry](../../../agent/tools/registry.py#L44) · [Plan execution](../../../agent/nodes/plan_execution.py#L140) · [Tham chiếu](../../../agent/nodes/util/arg_resolution.py#L54) |
| Cấu hình model | Catalog tách model, endpoint và biến credential. API danh sách model chỉ trả metadata công khai. Ngân sách token cho các bước suy luận và câu trả lời cuối đã tách riêng. [Catalog](../../../config/llm_providers.yaml) · [Models API](../../../app/api/v1/models.py#L17) · [Ngân sách token](../../../agent/models.py#L91) |
| Streaming | SSE đã có sự kiện tiến độ, delta câu trả lời và kết quả cuối. Với câu trả lời có nội dung, service commit tin nhắn assistant trước khi phát `message_completed` có ID lưu trữ. [Sự kiện agent](../../../app/services/agent_run.py#L106) · [Lưu kết quả](../../../app/services/chat_runs.py#L274) |

## P0 · Giới hạn đầu vào calculator

**Đã xử lý đường truyền chuỗi thô vào `sympify`.** Trước bản sửa, tool toán chuyển biểu thức từ model vào `sympify` sau khi bỏ khoảng trắng ở hai đầu. SymPy cảnh báo hàm dùng cơ chế đánh giá biểu thức Python và không phù hợp với đầu vào chưa được kiểm tra. Schema kiểu `str` và allowlist tên tool chỉ kiểm tra cấu trúc lời gọi. [Tài liệu SymPy](https://docs.sympy.org/latest/modules/core.html#sympy.core.sympify.sympify)

- **Bản sửa** Parser dựng đối tượng SymPy từ danh sách phép toán và hàm cho phép. Parser giới hạn độ dài, độ sâu, số thành phần và số mũ. Bốn tool dùng parser chạy trong tiến trình riêng có hạn 5 giây và giới hạn không gian địa chỉ trên Linux. [Parser](../../../agent/tools/calc/safe.py) · [Tiến trình tính toán](../../../agent/tools/calc/calculation_process.py)
- **Nghiệm thu** Các ca tính biểu thức, giải phương trình, đạo hàm và tích phân đều qua kiểm thử. Test cũng xác nhận cú pháp ngoài phạm vi và lũy thừa quá lớn bị từ chối, còn tiến trình quá hạn trả lỗi ở cấp tool. [Kiểm thử calculator](../../../tests/agent/tools/calc/test_calc_unit.py)

## P1 · Ổn định lượt chat

| Vấn đề đã xử lý | Hành vi hiện tại |
| --- | --- |
| **Thiếu Tavily chặn cả chat trực tiếp** | Tavily là tích hợp tùy chọn. Prompt, schema và thực thi dùng cùng registry theo cấu hình, còn prompt tạo câu trả lời biết khi nào tìm kiếm web không khả dụng. Đã kiểm tra chat trực tiếp và tool nội bộ với Tavily trống. [Registry](../../../agent/tools/registry.py) · [Generate](../../../agent/nodes/generate.py) |
| **Model thiếu key vẫn được nhận vào lượt chat** | `/models` trả `available` dựa trên key đã cấu hình. Chat, edit, hỏi từ đoạn chọn và regenerate xác thực model trước khi ghi thay đổi của lượt chat. Thiếu key trả HTTP 503 với mã `model_unavailable`. `.env.example` và README đã khớp nhóm Luna và Sol/Terra. [Models API](../../../app/api/v1/models.py) · [Chat API](../../../app/api/v1/chat.py) · [Mẫu env](../../../.env.example) |
| **Structured output lỗi và tham chiếu bước hỏng** | Structured output sai schema có lần sửa giới hạn. Lỗi upstream của model và tool có mã riêng. Planner dùng mã args để quyết định sửa bước, còn tham chiếu vào kết quả lỗi hoặc bị bỏ qua đánh dấu bước phụ thuộc là skipped. Planner có thể chạy tiếp các bước độc lập. [Planner](../../../agent/nodes/planner.py) · [Thực thi plan](../../../agent/nodes/plan_execution.py) · [Tham chiếu](../../../agent/nodes/util/arg_resolution.py) |
| **SSE báo thành công với câu trả lời rỗng** | Stream rỗng hoặc kết thúc trước khi có câu trả lời phát `empty_answer` và `done: error`. SSE thể hiện tool thành công, lỗi, bị bỏ qua hoặc plan thành công một phần. Các lỗi có mã và run ID. Client nhận thông báo đã lọc, còn log ghi loại lỗi và HTTP status upstream nếu có. Iterator và task phụ được dọn khi kết thúc lượt. [Sự kiện agent](../../../app/services/agent_run.py) · [Chat run](../../../app/services/chat_runs.py) |

## P2 · Tối ưu chất lượng và vận hành

| Hạng mục | Thay đổi và cách đo |
| --- | --- |
| **Ngân sách theo lượt** | Giới hạn độ dài plan, tổng số lần gọi LLM/tool, thời gian mỗi tích hợp và deadline cả lượt. Hiện giới hạn review, retry và token đầu ra áp dụng từng phần, còn planner thực thi cả danh sách bước nhận được. Đo số lần gọi, thời gian tới token đầu tiên và tổng thời gian theo ba nhánh. Thêm ca plan dài hoặc provider chậm để xác nhận ngân sách thực sự dừng lượt. [Planner](../../../agent/nodes/planner.py#L20) · [Thực thi plan](../../../agent/nodes/plan_execution.py#L140) · [Khởi tạo LLM](../../../agent/models.py#L114) |
| **Bớt context và round trip** | Đặt ngân sách prompt theo node. Giữ các lượt gần nhất và bằng chứng liên quan, bảo toàn kết quả mà bước sau tham chiếu. Hiện generate có thể nhận toàn bộ history và tool results, trong khi nhánh chọn tool đã cắt history. Args rỗng hợp lệ như `time_now` đã dùng giá trị mặc định của schema trực tiếp. So sánh token và số call trên hội thoại dài và ca một tool. [Lịch sử](../../../app/services/chat_runs.py#L198) · [Generate](../../../agent/nodes/generate.py#L30) · [Điền args](../../../agent/nodes/util/tool_invocation.py#L73) |
| **Đúng contract dữ liệu** | `calc_solve("x^2 + 1 = 0")` hiện trả lỗi khi ép nghiệm phức sang `float`. Chốt phạm vi nghiệm thực hay phức rồi trả kiểu phù hợp. Thêm ca kiểm thử cho nghiệm phức. [Calculator](../../../agent/tools/calc/calc_solve.py#L34) |
| **Vận hành nhiều worker** | Run, lịch sử sự kiện và queue SSE hiện nằm trong từng process. Nếu triển khai nhiều worker, worker khác có thể coi một run đang chạy là stale. Chuyển quyền sở hữu run sang trạng thái dùng chung, cập nhật trạng thái có điều kiện theo run ID và giới hạn bộ đệm SSE. Nghiệm thu bằng hai worker, hai lượt cùng session và reconnect sang worker khác. [Trạng thái run](../../../app/services/chat_runs.py#L30) · [Phục hồi run](../../../app/services/chat_runs.py#L95) · [Replay SSE](../../../app/services/chat_runs.py#L397) |

## RAG và guardrails

Hiện graph chưa nối retrieve, rerank hay guardrails. Tool chuyển tài liệu sang Markdown cũng đang đứng ngoài registry, còn `file_ids` là trường dự phòng. Nếu đưa vào phạm vi phát hành, RAG cần kiểm tra quyền truy cập theo user và dự án trước khi retrieve. Nội dung lấy từ web hoặc tài liệu đi vào prompt dưới vai trò dữ liệu nguồn. Nếu cần duyệt output trước khi hiển thị, đầu ra phải qua bước duyệt trước `message_delta`. Node đặt sau generate sẽ kiểm tra khi SSE đã phát nội dung. [Graph](../../../agent/graph.py#L70) · [Registry](../../../agent/tools/__init__.py#L13) · [API schema](../../../app/schemas/chat.py#L97) · [Guardrails](guardrails.md) · [Token SSE](../../../app/services/agent_run.py#L205)

## Kết quả kiểm chứng

- Sau P1, suite đạt **122 pass** trên PostgreSQL 17.12 tạm với Tavily để trống và các LLM được giả lập ở những ca cần gọi model. Hai test Tavily thật được lọc bằng `-m 'not integration'`.
- Các ca hồi quy gồm chat trực tiếp khi thiếu Tavily, cấu hình riêng từng nhóm key Vibi, regenerate khi key cũ bị thiếu, planner trả `None`, bỏ qua bước phụ thuộc bị lỗi, SSE rỗng và lỗi sau khi đã stream một phần.
- Endpoint Vibi trong catalog trả HTTP 410 trong lần chạy ban đầu. Vibi công bố `https://api.vibi.top/v1` và yêu cầu key cho endpoint tương ứng. Khả năng gọi model thật, structured output và streaming vẫn cần xác nhận với credential đúng môi trường. [Hướng dẫn kết nối Vibi](https://api.vibi.top/)

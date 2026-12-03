# Rà soát runtime và kiểm thử agent

[Kiến trúc agent](./agent-architecture.md) · [Kiến trúc dự án](../architecture.md) · [Contract chat](../../product/domain-architecture.md)

## Hành vi đang triển khai

| Hạng mục | Cơ chế và điểm kiểm tra |
|---|---|
| Định tuyến | OpenRouter Decisions là đường gọi chính cho route/review dùng model. LLM dự phòng xử lý lỗi API, phản hồi sai hoặc confidence thấp. Ngưỡng sai chặn lượt trước khi gọi model. [Client](../../../agent/routing/decisions_client.py) · [Kiểm thử graph](../../../tests/agent/test_graph_unit.py) |
| Công cụ | Tavily là tùy chọn. Tên và tham số tool được kiểm tra theo catalog. Lỗi thực thi tool đơn lẻ đưa graph quay lại chọn tool theo cấu hình. Plan chạy tuần tự, xử lý tham chiếu và giữ các bước độc lập khi một phụ thuộc lỗi. [Tool registry](./tools.md) · [Kiểm thử luồng](../../../tests/agent/test_p2_run.py) |
| Calculator | Parser dựng đối tượng SymPy từ danh sách phép toán và hàm cho phép, giới hạn kích thước biểu thức và chạy tính toán trong tiến trình riêng có timeout. Nghiệm thực hữu hạn có dạng số trong `solutions_numeric`; các nghiệm còn lại được biểu diễn bằng chuỗi. [Parser](../../../agent/tools/calc/safe.py) · [Tiến trình tính](../../../agent/tools/calc/calculation_process.py) · [Calc tests](../../../tests/agent/tools/calc/) |
| Thời gian và telemetry | Timeout toàn lượt mặc định `90` giây, model `30` giây, giá trị timeout tool `12` giây dành cho các tool đọc cấu hình này. Review, plan và retry có giới hạn riêng. Số lần gọi model/tool, thời gian tới token đầu tiên và tổng thời gian được ghi log. Token theo node được ghi khi provider gửi usage qua sự kiện chat model. [Timeout](../../../agent/nodes/util/run_budget.py) · [Chat run](../../../app/services/chat_runs.py) |
| SSE và DB | PostgreSQL lưu quyền thực thi và lịch sử event để kết nối lại. Reply rỗng trả `empty_answer`. Lượt lỗi có sự kiện `error` và `done`; lượt thành công có message assistant đã lưu trước khi UI nhận `message_completed`. [Kho lượt chạy](../../../app/services/chat_run_store.py) · [Kiểm thử chat](../../../tests/app/test_chat_domain.py) |

## Chạy kiểm thử

Cài dependency từ `requirements.txt` trong môi trường Python 3.11. Bộ test agent và converter chạy với model giả lập trong các ca cần gọi model. Nhóm live Tavily dùng marker `integration`.

```bash
python -m pytest -q tests/agent tests/rag -m 'not integration'
```

Nhóm `tests/app/` có các ca cần `DATABASE_URL` trỏ đến PostgreSQL dành riêng cho kiểm thử. Chạy `alembic upgrade head` trên database đó trước khi chạy suite. [Cấu hình pytest](../../../pytest.ini) · [Cách chạy backend](../../../README.md)

## Thiết kế mở rộng

[Guardrails](./guardrails.md) và [retrieve/rerank](./generate-and-rag-ports.md#thiết-kế-retrieve-và-rerank) là thiết kế mở rộng. Bộ converter sống trong `rag/ingest/` và có nhóm kiểm thử độc lập. [Pipeline tài liệu](../rag/ingest-pipeline.md)

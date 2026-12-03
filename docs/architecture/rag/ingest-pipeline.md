# Chuyển tài liệu sang Markdown và thiết kế ingest

[Kiến trúc dự án](../architecture.md) · [Thiết kế chunking](./chunking.md) · [Thiết kế retrieve và rerank](../agent/generate-and-rag-ports.md)

## Triển khai hiện tại

[rag.ingest.to_markdown()](../../../rag/ingest/to_markdown.py) nhận đường dẫn file cục bộ và suy định dạng từ phần mở rộng hoặc `source_type`. Hàm trả `ToMarkdownResult` gồm `source_path`, `source_type`, `markdown`, `char_count` cùng `output_path` và `pages` khi có. Tham số `pages` dùng chỉ số từ 0 cho PDF có lớp text. [Schema kết quả](../../../rag/ingest/types.py) · [Kiểm thử converter](../../../tests/rag/test_to_markdown.py)

| Định dạng | Xử lý |
|---|---|
| `.pdf` | Đọc lớp text với PyMuPDF4LLM |
| `.md`, `.markdown`, `.txt` | Đọc UTF-8 |
| `.docx` | Chuyển heading, đoạn văn và bảng đơn giản sang Markdown |

Ví dụ chuyển một số trang trong file cục bộ.

```python
from rag.ingest.to_markdown import to_markdown

result = to_markdown("example.pdf", pages=[0, 2], output_path="example.md")
print(result.char_count)
```

`document_to_markdown` bọc converter để dùng độc lập qua `get_document_tools()`. Chat hiện dùng các tool đăng ký trong [registry](../agent/tools.md).

## Thiết kế mở rộng

Phần dưới mô tả pipeline dự kiến từ upload tới vector. R2, bảng tài liệu, dedup, chunk, embedding và upsert thuộc thiết kế mở rộng. Tên bảng `documents` trong sơ đồ là schema đề xuất, cần thống nhất với domain file khi triển khai API upload.

## Làm / không làm


| Làm                                                                                      | Không làm                                                         |
| ---------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| Thứ tự bước + status trên `documents`                                                    | Semantic / agentic / late chunking (không phải MVP)               |
| Multi-source: PDF, `.md` sẵn, `.txt`, docs (`.docx`) → cùng pipeline sau khi có Markdown | OCR / scan PDF; `.doc` legacy; mọi định dạng office khác ở MVP    |
| Chunking: heading-aware MD + recursive token + overlap; parent–child retrieve            | Cắt fixed-size thuần; dựa `pymupdf4llm.to_chunks` làm nguồn chính |
| Input/output từng stage (contract thô)                                                   | HTTP và xác thực                                                |
| Gắn `project_id` xuyên suốt                                                              | Logic chat / LangGraph nodes                                      |
| Check trùng nội dung để bỏ qua chunk/embed                                               | Near-duplicate semantic (embedding similarity) — giai đoạn sau    |




### Định dạng nguồn trong pipeline dự kiến

Pipeline sẽ nhận các định dạng converter hỗ trợ, kiểm tra định dạng ở cửa upload và lưu `source_type` cùng tên file để phục vụ trích dẫn. Sau khi có Markdown, các định dạng dùng cùng luồng dedup, chunk, embed và upsert.

## Luồng tổng

```text
Client upload file (PDF | .md | .txt | .docx)
        │
        ▼
[1] UPLOAD + PERSIST
  → Cloudflare R2
  → Postgres `documents` (status=pending, storage_key/url, project_id,
                          source_type, filename, …)
        │
        ▼
[2] FETCH
  → tải bytes từ R2 (temp local / stream)
  → (optional) hash file bytes = file_sha256
        │
        ▼
[2b] DEDUP FILE (optional, sớm)
  → nếu cùng project đã có document ready cùng file_sha256
  → gắn duplicate_of → status=duplicate → STOP (không convert/chunk/embed)
        │
        ▼
[3] TO MARKDOWN          ← nhánh theo source_type
  → pdf:      PDF → Markdown (pymupdf4llm)     [pdf_to_md.py ✅]
  → markdown: đọc .md UTF-8 → Markdown        [load_text.py ✅]
  → text:     đọc .txt UTF-8 → plain text     [load_text.py ✅]
  → docx:     DOCX → Markdown                 [docx_to_md.py ✅]
  → entry:    rag.ingest.to_markdown(...)     [dispatcher ✅]
  → (optional) lưu .md phụ trên R2 / chỉ giữ in-memory cho bước sau
        │
        ▼
[4] DEDUP CONTENT    ← check trùng nội dung (hash markdown)
  → chuẩn hóa markdown nhẹ → content_sha256
  → nếu cùng project đã có document ready cùng content_sha256
  → gắn duplicate_of → status=duplicate → STOP (không chunk/embed/upsert)
        │
        ▼
[5] CHUNK            ← đã chốt: heading-aware + recursive + parent–child
  → Markdown → sections (parent) → child chunks (embed unit)
  → lưu PARENT store riêng; child chỉ giữ parent_id (+ citation meta)
        │
        ▼
[6] EMBED            ← chưa chốt model (gợi ý: text-embedding-3-small)
  → embed **child** text (+ optional heading_path prefix) → vectors
        │
        ▼
[7] UPSERT
  → Qdrant **1 collection / project** (vd. `proj_{project_id}`)
  → payload child: text, parent_id, citation fields, ids, source_type …
  → parent_text **không** nhét vào payload (Cách B)
        │
        ▼
[8] FINALIZE
  → documents.status = ready | failed | duplicate
  → chunk_count / error / duplicate_of / finished_at
```

**Retrieve lúc chat** không nằm trong pipeline này — xem port `retrieve` / `rerank` bên agent.

Document `duplicate` **không** có vector riêng; retrieve chỉ cần bản `ready` gốc (`duplicate_of`). Library UI vẫn hiện file vừa upload, có thể badge “trùng nội dung”.

## Status `documents` (gợi ý)


| Status       | Nghĩa                                                                             |
| ------------ | --------------------------------------------------------------------------------- |
| `pending`    | Đã có trên R2 + row DB; chưa / đang chờ xử lý                                     |
| `processing` | Đang to-markdown → dedup → chunk → embed → upsert                                 |
| `ready`      | Có vector, dùng được cho retrieve                                                 |
| `duplicate`  | Nội dung (hoặc file) trùng document khác trong cùng project; bỏ qua pipeline nặng |
| `failed`     | Lỗi ở bất kỳ stage; giữ `error` message                                           |




## Chi tiết từng stage



### 1. Upload + persist


|             |                                                                                                                                           |
| ----------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| **Input**   | file (`pdf`, `md`, `txt`, `docx`), `user_id`, `project_id`                                                                             |
| **Output**  | `document_id`, `storage_key` / URL R2, `status=pending`, `source_type`                                                                    |
| **Chỗ**     | `app/services` + storage client R2 + DB                                                                                                   |
| **Ghi chú** | API có thể trả `pending` ngay; ingest chạy sync ngắn hoặc `workers/`. Validate extension/MIME → set `source_type`. Reject type ngoài MVP. |




### 2. Fetch


|            |                                                                     |
| ---------- | ------------------------------------------------------------------- |
| **Input**  | `storage_key`                                                       |
| **Output** | path tạm hoặc bytes (PDF / MD / TXT / DOCX); optional `file_sha256` |
| **Chỗ**    | `rag/ingest` (hoặc storage helper dùng chung)                       |




### 2b. Dedup file *(optional)*


|                 |                                                                                           |
| --------------- | ----------------------------------------------------------------------------------------- |
| **Input**       | `file_sha256`, `project_id`                                                               |
| **Output**      | `hit: document_id` hoặc miss                                                              |
| **Chỗ dự kiến** | `rag/ingest/dedup.py` + lookup DB                                                         |
| **Ghi chú**     | Bắt file upload y hệt (byte-identical), **mọi** `source_type`. Rẻ, làm trước to-markdown. |




### 3. To Markdown *(nhánh theo* `source_type`*)*


|            |                                                      |
| ---------- | ---------------------------------------------------- |
| **Input**  | đường dẫn cục bộ + `source_type` tùy chọn                         |
| **Output** | Markdown string (+ optional path `.md` phụ)          |
| **Chỗ**    | dispatcher `rag/ingest/to_markdown.py` + converter theo type |



| `source_type` | Hành vi                                                                | Module                           |
| ------------- | ---------------------------------------------------------------------- | -------------------------------- |
| `pdf`         | PDF → MD (text layer)                                                  | `rag/ingest/pdf_to_md.py` ✅      |
| `markdown`    | Decode UTF-8 (optional strip BOM); **không** convert                   | `load_text.py` ✅                 |
| `text`        | Decode UTF-8 (optional strip BOM); **không** convert; coi như MD phẳng | `load_text.py` ✅                 |
| `docx`        | DOCX → MD (python-docx)                                                | `rag/ingest/docx_to_md.py` ✅     |
| *(dispatcher)* | Chọn nhánh theo `source_type` / extension                             | `rag/ingest/to_markdown.py` ✅    |


**Ghi chú:**

- Chunking chỉ cần Markdown (hoặc text tương thích) — mọi format hội tụ tại đây.
- PDF: scan/OCR = giai đoạn sau.
- DOCX: giữ heading/structure càng gần MD càng tốt (để heading-aware chunk ăn được); bảng/ảnh phức tạp = best-effort MVP.
- `.md` sẵn: nếu user upload MD “bẩn” (HTML lẫn, encoding lạ) → normalize nhẹ ở dedup; không parse HTML full ở MVP.
- `.txt`: thường **không có heading** `#` → stage chunk vẫn chạy heading-aware nhưng thường ra **1 parent lớn** rồi recursive + overlap cắt child; không cần pipeline chunk riêng ở MVP.



### 4. Dedup content *(nội dung trùng)*


|                 |                                                                                 |
| --------------- | ------------------------------------------------------------------------------- |
| **Input**       | Markdown, `project_id`, `document_id`                                           |
| **Output**      | `DedupResult(is_duplicate, duplicate_of?, content_sha256)`                      |
| **Chỗ dự kiến** | `rag/ingest/dedup.py` — `content_fingerprint(markdown)` + `find_duplicate(...)` |


**Cách làm (MVP):**

1. Normalize markdown nhẹ: strip, thống nhất `\n`, có thể collapse khoảng trắng thừa
2. `content_sha256 = sha256(normalized_utf8)`
3. Tra DB trong **cùng** `project_id`: đã có row `status=ready` (hoặc `duplicate` trỏ về ready) với cùng `content_sha256`?
4. Hit → set `duplicate_of = <id gốc>`, `status=duplicate`, **return sớm**
5. Miss → lưu `content_sha256` trên document hiện tại → tiếp tục chunk

**Phạm vi trùng:** theo **project** (hai project khác nhau vẫn ingest riêng — kho file/vector tách). Trùng **xuyên format** vẫn bắt được nếu cùng nội dung Markdown sau convert (vd. PDF và `.md` cùng text → cùng `content_sha256`).

**Không làm ở MVP:** so khớp “gần giống” bằng embedding cosine — đắt và phức tạp hơn hash.

**Cột DB gợi ý trên** `documents`**:**

```text
source_type        text not null   -- pdf | markdown | text | docx
file_sha256        text nullable
content_sha256     text nullable
duplicate_of       UUID FK → documents.id nullable
```

Index: `(project_id, content_sha256)`, `(project_id, file_sha256)`.

### 5. Chunk *(đã chốt)*

**Tên kỹ thuật:** Heading-aware Markdown chunking + recursive token split (có overlap) + **parent–child** retrieval (small-to-big).

**Chi tiết đầy đủ (ví dụ, edge cases, pseudo-code, so sánh kỹ thuật):** [chunking.md(./chunking.md).


|                 |                                                 |
| --------------- | ----------------------------------------------- |
| **Input**       | Markdown (+ metadata document/project)          |
| **Output**      | `parents[]` + `children[]` (embed unit = child) |
| **Chỗ dự kiến** | `rag/ingest/chunking.py`                        |


```text
Markdown → split heading → PARENT sections
         → recursive + overlap nếu dài → CHILD chunks
Persist: ParentRecord (store riêng, Cách B) + child → Qdrant
Chat:    search child → load parent_id → generate (+ citation)
```


| Tầng       | Vai trò                                                                                  |
| ---------- | ---------------------------------------------------------------------------------------- |
| **Child**  | Embed + vector search; payload có `parent_id`, `filename`, `heading_path`, `source_type` |
| **Parent** | Store riêng → expand sau retrieve                                                        |


Knob / contract / citation / Cách B: xem [chunking.md(./chunking.md). Port retrieve: [../agent/generate-and-rag-ports.md](../agent/generate-and-rag-ports.md).

### 6. Embed *(chưa chốt)*


|                 |                         |
| --------------- | ----------------------- |
| **Input**       | `list[Chunk]`           |
| **Output**      | `list[{chunk, vector}]` |
| **Chỗ dự kiến** | `rag/embeddings.py`     |


**Ứng viên:** OpenAI embeddings / model local / provider khác — chọn khi có cost/latency target.

### 7. Upsert vectorstore *(đã chốt scope)*


|                 |                                                                  |
| --------------- | ---------------------------------------------------------------- |
| **Input**       | child vectors + payload (không có `parent_text`) + ParentRecords |
| **Output**      | point ids / count; parents đã persist                            |
| **Chỗ dự kiến** | `rag/vectorstore.py` (Qdrant) + parent store (Postgres)          |
| **Scope**       | **1 collection / project** — tên gợi ý `proj_{project_id}`       |


Tạo collection khi project được tạo (hoặc lazy lúc ingest đầu). Xóa project → xóa collection + rows parent/document liên quan.

Không dùng 1 collection chung cả app + filter `project_id` (đã bỏ phương án này).

### 8. Finalize


|            |                                                                              |
| ---------- | ---------------------------------------------------------------------------- |
| **Input**  | success / duplicate / exception                                              |
| **Output** | `documents.status`, `chunk_count`, `duplicate_of`, `error`                   |
| **Chỗ**    | orchestrator ingest (`rag/ingest/pipeline.py`) gọi ngược DB qua port/service |



# SeekCourse 项目需求与开发规范

| 项目 | 约定 |
| --- | --- |
| 项目名称 | 基于 SeekDB 的智能课程管理与学习知识库系统 |
| 文档版本 | `v1.0`，首版开发基线 |
| 适用范围 | 两人小组的综合实验开发、联调、测试及验收 |
| 技术栈 | WSL2 / Ubuntu 24.04、Python 3.12、FastAPI、嵌入式 SeekDB、PyMySQL、原生 HTML/JS、Tailwind CSS、Sentence Transformers、DeepSeek API |
| 部署方式 | Uvicorn 单 worker，应用和前端同源，SeekDB 数据目录持久化 |

文中的“必须”是首版验收条件。涉及接口字段、权限、事务或数据模型的变更，由两位成员先更新本文件，再同步代码、OpenAPI 和测试用例。

## 1. 业务需求与范围

| 编号 | 需求 | 完成条件 |
| --- | --- | --- |
| `FR-01` | 账号与权限 | 教师和学生可注册、登录和修改本人昵称。教师注册需邀请码。服务端校验身份、角色以及对象归属。 |
| `FR-02` | 课程 | 教师新增、查询、修改和删除本人课程。已登录用户浏览课程目录，按课程名称、教师条件查询。 |
| `FR-03` | 选课与退课 | 学生查看已选课程、选课及退课。重复选课、超容量、重复退课给出明确提示，人数和选课记录保持一致。 |
| `FR-04` | 教学资料 | 教师上传、修改、下载和删除本人课程公共资料。已选课学生可查询及下载公共资料。 |
| `FR-05` | 学生笔记 | 学生在已选课程上传、查阅、修改、下载和删除自己的私有笔记。两位学生之间及教师与学生之间均隔离私有笔记。 |
| `FR-06` | 查询和统计 | 按课程及资料条件分页查询。教师查询本人课程的容量、选课记录计数、剩余容量和公共资料数。 |
| `FR-07` | 课程问答 | 学生在一门已选课程内提问。后端从授权公共资料和本人笔记中检索并生成带来源的回答，记录本人问答历史。 |
| `FR-08` | 权限变更 | 退课后保留私有笔记，但暂停该课程的资料、问答及历史访问。重新选课后恢复笔记访问，从新的选课记录开始维护问答历史。资料删除后从新检索及旧回答详情中撤回相关内容。 |
| `FR-09` | 课程实验交付 | 完成实验 0 和实验 1。提交代码、运行说明、设计文档、SQL、测试证据及演示材料。 |

首版采用单课程问答、教师自助管理本人课程、TXT/Markdown/文本型 PDF、同步上传与非流式回答。课程资料中的“公共”指该课教师和已选学生可访问。课程目录可见性与资料可见性独立。

### 1.1 权限矩阵

| 操作 | 本课教师 | 其他教师 | 已选学生 | 未选学生 |
| --- | --- | --- | --- | --- |
| 浏览课程和课程详情 | 允许 | 允许 | 允许 | 允许 |
| 修改、删除课程及查看统计 | 允许 | 禁止 | 禁止 | 禁止 |
| 选课 | 禁止 | 禁止 | 返回重复选课 | 容量允许时可选 |
| 退课 | 禁止 | 禁止 | 允许 | 返回无选课记录 |
| 访问本课公共资料 | 允许 | 禁止 | 允许 | 禁止 |
| 上传或修改公共资料 | 允许 | 禁止 | 禁止 | 禁止 |
| 查询、上传、修改或删除私有笔记 | 禁止 | 禁止 | 仅本人 | 禁止 |
| 课程问答与问答历史 | 禁止 | 禁止 | 仅本人及当前选课记录 | 禁止 |

API 从认证身份推导 `student_id`、`teacher_id`、`owner_id` 和 `visibility`。访问嵌套对象时 SQL 必须同时限定课程和对象 ID。权限失败不得暴露他人资料是否存在，具体状态码见第 4 节。

## 2. 数据库设计

业务与向量数据统一由 SeekDB 管理。实验 0 和实验 1 可使用 `pyseekdb` Collection API。综合项目采用嵌入式运行时与 PyMySQL，资料向量存于 `material_chunks.embedding`，分块 ID 即向量键。这样原文件、分块和向量由同一 SQL 事务保存。开发起步时，以最终目标环境验证连接接口、事务和 DDL，再锁定 Python 包与嵌入式引擎版本。 [SeekDB 嵌入式连接](https://github.com/oceanbase/seekdb#embedded-use) · [向量数据类型](https://docs.seekdb.ai/seekdb/vector-data-type/) · [HNSW 索引](https://docs.seekdb.ai/seekdb/hnsw-index/)

```mermaid
erDiagram
    USERS ||--o{ COURSES : teaches
    USERS ||--o{ ENROLLMENTS : enrolls
    COURSES ||--o{ ENROLLMENTS : has
    USERS ||--o{ MATERIALS : owns
    COURSES ||--o{ MATERIALS : contains
    MATERIALS ||--o{ MATERIAL_CHUNKS : splits_into
    ENROLLMENTS ||--o{ QA_LOGS : scopes
```

### 2.1 关系模式与字段

所有 `id` 和 `*_id` 为正数 `BIGINT`。业务主键使用 `AUTO_INCREMENT`，主键禁止复用。字符串采用 `utf8mb4`。除明确注明可空的字段外，全部使用 `NOT NULL`。时间字段为 `DATETIME(6)`，数据库会话使用 UTC。创建时间写入一次，`updated_at` 在有效变更时由应用更新。

| 表 | 字段、类型及约束 |
| --- | --- |
| `users` | `id` PK，`username VARCHAR(32)` UNIQUE，`display_name VARCHAR(50)`，`password_hash VARCHAR(255)`，`role VARCHAR(7)` CHECK 为 `teacher/student`，`created_at`，`updated_at`。用户名保存规范化的小写值。 |
| `courses` | `id` PK，`teacher_id` FK → `users.id`，`title VARCHAR(100)`，`description VARCHAR(2000)` 默认空串，`capacity INT` CHECK 为 `1..500`，`enrolled_count INT` 默认 `0`，CHECK `0 <= enrolled_count AND enrolled_count <= capacity`，`revision INT` 默认 `1` 且大于 `0`，`created_at`，`updated_at`。 |
| `enrollments` | `id` PK，`student_id` FK → `users.id`，`course_id` FK → `courses.id`，`created_at`，UNIQUE `(student_id, course_id)`。`id` 标识一次选课，退课后重新选课生成新 ID。 |
| `materials` | `id` PK，`course_id` FK → `courses.id`，`owner_id` FK → `users.id`，`visibility VARCHAR(7)` CHECK 为 `public/private`，`title VARCHAR(120)`，`filename VARCHAR(180)`，`media_type VARCHAR(64)`，`size_bytes INT` CHECK 为 `1..5242880`，`content LONGBLOB`，`revision INT` 默认 `1` 且大于 `0`，`created_at`，`updated_at`。 |
| `material_chunks` | `id` PK，`material_id` FK → `materials.id`，`ordinal INT` CHECK 大于等于 `0`，`page_number INT NULL`（若有值则大于等于 `1`），`text TEXT`，`embedding VECTOR(512)`，UNIQUE `(material_id, ordinal)`。 |
| `qa_logs` | `id` PK，`enrollment_id` FK → `enrollments.id`，`question VARCHAR(1000)`，`status VARCHAR(20)` CHECK 为 `answered/no_context`，`answer TEXT`，`model VARCHAR(100) NULL`（仅 `no_context` 为 `NULL`），`citations JSON`，`context_sources JSON`，`created_at`。`no_context` 时两组 JSON 均为 `[]`。 |

`citations` 保存对用户可见的 `n`、`material_id`、`chunk_id` 和 `material_revision`。`context_sources` 保存送往模型的所有分块的 `material_id`、`chunk_id` 和 `material_revision`，包括回答没有显式引用的分块。资料标题、类型、页码从当前有效行读取。历史引用采用 JSON 快照，应用按第 3 节规则验证其有效性。

FK 默认使用 `RESTRICT`。`qa_logs.enrollment_id` 使用 `ON DELETE CASCADE`，退课事务清除该次问答历史。`material_chunks.material_id` 使用 `ON DELETE CASCADE`，资料删除时清除对应向量。教师角色、学生角色、课程归属和资料可见性之间的跨表约束由业务服务在 SQL 事务内执行。

### 2.2 索引与关键查询

| 表 | 索引 | 作用 |
| --- | --- | --- |
| `users` | UNIQUE `(username)` | 注册去重、登录定位。 |
| `courses` | `(teacher_id, id)` | 教师课程管理、按教师筛选和统计。 |
| `enrollments` | UNIQUE `(student_id, course_id)`、`(course_id, student_id)` | 本人选课列表和授权检查、按课计数。 |
| `materials` | `(course_id, visibility, id)`、`(owner_id, course_id, visibility, id)` | 按课程列公共资料、按归属列本人笔记。 |
| `material_chunks` | UNIQUE `(material_id, ordinal)`、`VECTOR INDEX` HNSW/L2 `(embedding)` | 文档分块查询和向量索引。 |
| `qa_logs` | `(enrollment_id, id)` | 选课实例内的历史和删除。 |

迁移须核对外键所需索引和引擎生成的索引，避免重复。课程名、资料名使用小规模数据下的包含查询。用户输入中的 `%`、`_` 和转义符按字面处理。`queries.sql` 至少包含课程与教师 JOIN、学生已选课程 JOIN、课程统计、事务分步 SQL 和授权向量查询。统计分别聚合选课记录和公共资料，再 JOIN 到课程。`enrolled_count` 字段用于容量控制，统计接口同时展示实际记录计数，便于核对一致性。

## 3. 业务事务与检索

### 3.1 事务约定

- 每个写业务使用一个显式事务和一个专用连接。服务层统一提交及回滚，仓储层接收现有连接。使用参数化 SQL，按白名单构造可选条件。路由返回成功前必须确认提交完成。
- 写事务使用 `READ COMMITTED`，列表计数及多语句读取使用只读一致性快照，启动验证须检查目标版本实际行为。凡是修改同一课程状态、选课或资料，都先锁 `courses` 对应行，再访问相关业务行。锁内只做数据库操作，文件解析、Embedding 和模型调用在事务外完成。
- 选课顺序为锁课程、查重复、查容量、插入选课记录、更新人数、提交。同一课程的最后一个名额只允许一个请求成功。退课顺序为锁课程、查本人选课、删除记录、更新人数、提交。删除 SQL 影响行数必须为 `1` 才能减人数。
- 修改课程时在锁内验证 `revision` 和容量。课程删除只允许没有选课记录且没有资料的课程。资料需要先由各所有者删除，退课后保留的私有笔记同样会阻止课程删除。原学生可在有名额时重新选课并自行清理笔记。
- 资料上传先做权限检查、大小及格式校验、解析和向量生成，再在事务内锁课程并复核权限。学生写入必须使用同一次选课的 `id`，防止上传期间退课又重选时旧请求继续写入。更新资料还须检查提交的 `revision`。替换文件时在同一事务更新文件及元数据、删除旧分块并写入新分块。只改标题时保留分块并递增 `revision`。
- 课程和资料的更新及删除使用 `X-Expected-Revision` 防止覆盖其他请求已提交的修改。事务确定回滚的锁超时和死锁返回 `503 DB_BUSY`。提交结果不明确时返回 `503 DB_OUTCOME_UNKNOWN`，前端先查询实际状态，再由用户决定是否重试。选课可通过 GET 查询当前状态，资料可通过列表核对。

### 3.2 上传与文本向量化

- 每次上传一个文件，上限 `5 MiB`，HTTP multipart 整体上限 `6 MiB`，须在读取时累计字节。后端读取安全的文件基本名，并校验扩展名与内容。`.txt` 和 `.md` 按 UTF-8 解码并拒绝 NUL 字节，`.pdf` 由 `pypdf` 验证并提取文本。PDF 限 `100` 页，空文档、加密 PDF、无法抽取文本的文件和读取失败均按接口错误返回。
- 文本统一换行，去除仅包含空白的片段，保留 PDF 页码。提取文本总量上限 `100000` 字符。按模型 tokenizer 切为最多 `384` token 的块，目标重叠 `64` token，块数上限 `512`。PDF 按页切块，页码从 `1` 开始，分块序号从 `0` 开始。
- 底层使用 `SentenceTransformer.encode(..., normalize_embeddings=True)`，校验每个向量恰有 `512` 个有限数值。提问向量使用同一模型及同一归一化方式。模型版本固定在配置与运行说明，变更模型后必须重算现有向量。文件下载从授权 SQL 读取原始字节，以附件返回。 [BAAI 模型卡](https://huggingface.co/BAAI/bge-small-zh-v1.5)

### 3.3 RAG 权限与回答流程

1. 验证学生身份、课程存在及当前选课。生成查询向量后，通过一次 SQL 查询将该选课 ID、课程、资料可见性和所有者约束绑定在候选集上，再取向量距离最小的 `8` 条。首版使用精确排序，距离并列按分块 ID 升序。保留 HNSW DDL 用于验收索引演示，使用不含私有数据的测试集，并以实际执行计划记录是否命中索引。切换线上问答到 ANN 需通过同一组权限和一致性用例。 [HNSW 查询语法与过滤](https://docs.seekdb.ai/seekdb/hnsw-index/)
2. 送入模型前，在短事务内锁课程，核验选课 ID 与候选分块的课程、权限和资料版本。验证通过后结束该事务，使用当前有效分块构造带编号的上下文。题目和选中的片段由服务器发给 DeepSeek，问答页在提交按钮附近说明发送范围。外部生成使用 `OpenAI(...).chat.completions.create(...)`，模型名称由环境变量提供。连接超时 `5s`，读取超时 `30s`，关闭 SDK 自动重试。 [DeepSeek 接入文档](https://api-docs.deepseek.com/)
3. 服务端把课件和笔记内容作为引用材料传入。模型输出统一为 JSON 对象 `{"answer":"..."}`，回答正文使用 `[1]` 等编号引用上下文。服务端解析输出，要求正文为 1–4000 字符、至少包含一处合法引用且不存在越界编号，按实际引用匹配来源。零候选时返回 `no_context` 和固定文案 `当前课程暂无可用的学习资料。`，省去外部调用。
4. 生成后以新事务锁课程，核验同一次选课仍有效，且送入模型的**每一份**分块和资料版本仍有效，然后写入 `qa_logs`，提交后才返回回答。退课、删除或更新先于该事务提交时，丢弃生成结果并返回 `409 QA_CONTEXT_CHANGED`。外部请求使用调用前的授权快照，已发送的请求无法由这次数据库检查撤回。
5. 历史读取以当前选课 ID 为范围。问答列表仅返回问题和摘要字段，详情读取重新检查所有 `context_sources`，任何来源失效时返回 `409 QA_CONTEXT_CHANGED`。引用链接使用资料详情 API，直接打开时同样鉴权。资料删除无需修改历史 JSON，也不会把旧正文或旧片段发回浏览器。

核心检索 SQL 形状如下。绑定参数依次为查询向量、选课 ID、当前学生 ID、课程 ID、当前学生 ID 和 `top_k`。

```sql
SELECT mc.id AS chunk_id, mc.text, mc.page_number,
       m.id AS material_id, m.revision AS material_revision,
       m.title, m.visibility, L2_DISTANCE(mc.embedding, %s) AS distance
FROM enrollments AS e
JOIN materials AS m ON m.course_id = e.course_id
JOIN material_chunks AS mc ON mc.material_id = m.id
WHERE e.id = %s AND e.student_id = %s AND e.course_id = %s
  AND (m.visibility = 'public'
       OR (m.visibility = 'private' AND m.owner_id = %s))
ORDER BY distance ASC, mc.id ASC
LIMIT %s;
```

## 4. HTTP API 契约

### 4.1 通用约定

- 业务路径统一以 `/api/v1` 开头。下文路径均相对此前缀。静态应用从 `/` 访问，API 探索使用 `/docs` 和 `/openapi.json`。
- 默认输入和输出为 JSON UTF-8。上传及资料更新使用 `multipart/form-data`。删除成功返回 `204` 且无响应体。JSON 字段统一 `snake_case`，未知字段返回 `422`。
- 业务 ID 在网络上是正十进制字符串，长度最多 19 位，值不得超过有符号 `BIGINT` 上限。应用内部使用 Python `int`。时间为 RFC 3339 UTC 字符串，如 `2026-12-10T10:30:00Z`。枚举区分大小写。容量、计数、版本及分页参数为 JSON 整数。
- 除注册、登录及健康检查外，请求必须携带 `Authorization: Bearer <token>`。使用 `pwdlib.PasswordHash.recommended()` 存储 Argon2id 密码哈希，`PyJWT` 签发 HS256 JWT，时效 `3600` 秒，固定校验 `alg`、`sub`、`iss=seekcourse`、`aud=seekcourse-web`、`iat` 和 `exp`。`sub` 为用户 ID，角色从用户表读取。浏览器将令牌保存在当前标签页的 `sessionStorage`，退出时删除令牌及当前视图数据。
- 带分页的查询接受 `page` 默认 `1`、范围 `1..10000`，`page_size` 默认 `20`、范围 `1..100`。返回 `Page<T>`，字段为 `items: T[]`、`page: int`、`page_size: int`、`total: int`。`total` 为同一过滤条件的完整匹配计数。分页查询及计数使用同一个一致性读快照或同一条 SQL，资料查询需在授权范围内计算总数。页号超出实际结果时返回空数组。列表排序均在接口表中定义。
- 可写的课程和资料返回 `revision`。课程和资料的 PATCH 与 DELETE 必须发送 `X-Expected-Revision`，其值为此前读取的 `revision`，如 `X-Expected-Revision: 3`。仅接受 `1..2147483647` 的十进制整数。缺失返回 `428 REVISION_REQUIRED`，格式错误返回 `422 VALIDATION_ERROR`，版本过期返回 `412 STALE_REVISION`。选课状态变更只更新人数，不改变课程编辑版本，统计和详情按实时查询返回。
- 新建资源返回 `201`。具有独立 GET 路径的资源在 `Location` 中返回其路径。接口响应带 `X-Request-ID`，业务响应使用 `Cache-Control: no-store`。复合查询不使用中间结果缓存。
- 所有 PATCH 至少提供一个可变字段，显式 `null` 为非法输入。文本字段默认去除首尾空白，再校验长度。密码和注册码按原值校验。所有长度按 Unicode 字符数计算，文件大小按字节。

### 4.2 请求与响应模型

`ID` 表示业务 ID 字符串，`Time` 表示 UTC 时间字符串，`?` 代表字段可省略。响应模型的 `null` 表示响应中该字段存在且允许为空。

| 模型 | 字段及规则 |
| --- | --- |
| `RegisterIn` | `username: str`，去除首尾空白并转小写后匹配 `[a-z0-9_]{3,32}`。`password: str`，8–128 字符。`display_name: str`，1–50 字符。`role: teacher\|student`。`teacher_invite_code?: str`，教师注册必填且至多 128 字符，学生注册时禁止传入。邀请码与环境变量做常量时间比较。 |
| `LoginIn` | `username: str` 同注册规则。`password: str`，8–128 字符。账号不存在与密码错误统一返回 `INVALID_CREDENTIALS`。 |
| `User` | `id: ID`，`username: str`，`display_name: str`，`role: teacher\|student`，`created_at: Time`。 |
| `ProfilePatch` | `display_name: str`，1–50 字符。 |
| `Token` | `access_token: str`，`token_type: "bearer"`，`expires_in: int`，`user: User`。 |
| `CourseCreate` | `title: str`，1–100 字符。`description?: str`，0–2000 字符，默认空串。`capacity: int`，1–500。 |
| `CoursePatch` | `title?`、`description?`、`capacity?`，沿用创建校验。 |
| `TeacherSummary` | `id: ID`，`display_name: str`。 |
| `Course` | `id: ID`，`title: str`，`description: str`，`teacher: TeacherSummary`，`capacity: int`，`enrolled_count: int`，`remaining_capacity: int`，`is_enrolled: bool`，`revision: int`，`created_at: Time`，`updated_at: Time`。教师的 `is_enrolled` 恒为 `false`。 |
| `Enrollment` | `id: ID`，`course: Course`，`created_at: Time`。课内 `is_enrolled` 恒为 `true`。 |
| `CourseStats` | `course: Course`，`enrollment_record_count: int`，`public_material_count: int`。容量和剩余容量在 `course` 内返回。 |
| `MaterialCreate` | 表单字段 `title: str`，1–120 字符，`file: file`，规则见第 3.2 节。 |
| `MaterialPatch` | 表单字段 `title?: str`，1–120 字符，`file?: file`。至少提供一项。 |
| `Material` | `id: ID`，`course_id: ID`，`owner_id: ID`，`visibility: public\|private`，`title: str`，`filename: str`，`media_type: str`，`size_bytes: int`，`revision: int`，`created_at: Time`，`updated_at: Time`。 |
| `AskIn` | `question: str`，1–1000 字符。 |
| `Citation` | `n: int`，上下文中的原始编号，从 `1` 开始。`course_id: ID`，`material_id: ID`，`chunk_id: ID`，`title: str`，`visibility: public\|private`，`page_number: int\|null`。引用按 `n` 升序，编号可不连续。 |
| `QAListItem` | `id: ID`，`course_id: ID`，`question: str`，`status: answered\|no_context`，`created_at: Time`。 |
| `QA` | `QAListItem` 的全部字段，加 `answer: str`，`model: str\|null`，`citations: Citation[]`。`no_context` 对应 `citations: []` 和 `model: null`。 |
| `Health` | `status: "ok"\|"unavailable"`。 |

### 4.3 接口清单

下表的 `{course_id}`、`{material_id}` 和 `{qa_id}` 均采用 `ID`。`q` 为可选标题包含查询，传入时为 1–100 字符，忽略英文字母大小写。`teacher_id` 为可选精确 ID。表中列业务错误，通用错误见第 4.4 节。

| 方法和路径 | 调用范围 | 输入 | 成功 | 业务错误与行为 |
| --- | --- | --- | --- | --- |
| `POST /auth/register` | 公开 | `RegisterIn` | `201 User` | `403 TEACHER_INVITE_INVALID`，`409 USERNAME_TAKEN`。账号为当前用户资源，`Location` 省略。 |
| `POST /auth/login` | 公开 | `LoginIn` | `200 Token` | `401 INVALID_CREDENTIALS`。 |
| `GET /users/me` | 已登录 | 无 | `200 User` | 返回当前身份的用户资料。 |
| `PATCH /users/me` | 已登录 | `ProfilePatch` | `200 User` | 更新当前用户的昵称。 |
| `GET /courses` | 已登录 | 分页、`q?`、`teacher_id?` | `200 Page<Course>` | 默认 `id DESC`。 |
| `POST /courses` | 教师 | `CourseCreate` | `201 Course` | 归属由当前教师确定。 |
| `GET /courses/{course_id}` | 已登录 | 无 | `200 Course` | `404 COURSE_NOT_FOUND`。 |
| `PATCH /courses/{course_id}` | 本课教师 | `X-Expected-Revision`、`CoursePatch` | `200 Course` | `404 COURSE_NOT_FOUND`，`409 CAPACITY_BELOW_ENROLLED`。 |
| `DELETE /courses/{course_id}` | 本课教师 | `X-Expected-Revision` | `204` | `404 COURSE_NOT_FOUND`，`409 COURSE_HAS_DEPENDENCIES`。 |
| `GET /courses/{course_id}/stats` | 本课教师 | 无 | `200 CourseStats` | `404 COURSE_NOT_FOUND`。 |
| `GET /users/me/enrollments` | 学生 | 分页 | `200 Page<Enrollment>` | `enrollments.id DESC`。 |
| `GET /courses/{course_id}/enrollment` | 学生 | 无 | `200 Enrollment` | `404 COURSE_NOT_FOUND` 或 `404 ENROLLMENT_NOT_FOUND`。 |
| `POST /courses/{course_id}/enrollment` | 学生 | 无请求体 | `201 Enrollment` | `404 COURSE_NOT_FOUND`，`409 ALREADY_ENROLLED`，`409 COURSE_FULL`。优先判断重复选课。 |
| `DELETE /courses/{course_id}/enrollment` | 学生 | 无 | `204` | `404 COURSE_NOT_FOUND` 或 `404 ENROLLMENT_NOT_FOUND`。 |
| `GET /courses/{course_id}/materials` | 本课教师、已选学生 | 分页、`q?`、`visibility?: public\|private` | `200 Page<Material>` | 教师查询公共资料。学生默认合并公共资料与本人笔记。教师传 `private` 返回空页。按 `materials.id DESC`。 |
| `POST /courses/{course_id}/materials` | 本课教师、已选学生 | `MaterialCreate` | `201 Material` | 教师创建 `public`，学生创建 `private`。文件、模型及并发错误见下表。 |
| `GET /courses/{course_id}/materials/{material_id}` | 本课教师、已选学生 | 无 | `200 Material` | 查具体资料时应用可见性规则。 |
| `GET /courses/{course_id}/materials/{material_id}/download` | 本课教师、已选学生 | 无 | `200` 文件字节流 | 返回 `Content-Type`、`Content-Length`、安全编码的 `Content-Disposition: attachment` 及 `X-Content-Type-Options: nosniff`。 |
| `PATCH /courses/{course_id}/materials/{material_id}` | 资料所有者且仍有课程权限 | `X-Expected-Revision`、`MaterialPatch` | `200 Material` | 可见但无编辑权的资料返回 `403 FORBIDDEN`。 |
| `DELETE /courses/{course_id}/materials/{material_id}` | 资料所有者且仍有课程权限 | `X-Expected-Revision` | `204` | 可见但无删除权的资料返回 `403 FORBIDDEN`。 |
| `POST /courses/{course_id}/questions` | 已选学生 | `AskIn` | `201 QA` | `409 QA_CONTEXT_CHANGED`，`502 LLM_BAD_RESPONSE`，`503 EMBEDDING_UNAVAILABLE`，`503 LLM_UNAVAILABLE`，`504 LLM_TIMEOUT`。 |
| `GET /courses/{course_id}/questions` | 已选学生 | 分页 | `200 Page<QAListItem>` | 仅当前选课日志，`qa_logs.id DESC`。 |
| `GET /courses/{course_id}/questions/{qa_id}` | 已选学生本人 | 无 | `200 QA` | `404 QA_NOT_FOUND`，`409 QA_CONTEXT_CHANGED`。 |
| `GET /health/live` | 公开 | 无 | `200 Health` | 检查 HTTP 进程存活。 |
| `GET /health/ready` | 公开 | 无 | `200 Health` | 数据库无法探测或迁移版本不匹配时返回 `503 Health`。外部生成服务故障时，业务 API 仍可使用。 |

资料及问答接口的判断顺序为认证、角色、课程存在、课程权限、资源归属、写入前置条件。课程不存在返回 `404 COURSE_NOT_FOUND`，非本课教师使用教师资源管理或统计接口也返回该错误。未选课学生访问资料或问答返回 `403 NOT_ENROLLED`。资料接口中其他教师访问非本人课程返回 `403 FORBIDDEN`。资料 ID 与课程不符或对调用者不可见统一返回 `404 MATERIAL_NOT_FOUND`。属于其他选课记录的问答 ID 返回 `404 QA_NOT_FOUND`。

### 4.4 错误格式

除健康检查的固定结构，错误响应采用如下 JSON。`details` 总是数组，可为空。验证失败可返回字段位置和安全文案，避免回显密码、令牌、文件内容、上游响应和 SQL。

```json
{
  "error": {
    "code": "COURSE_FULL",
    "message": "该课程名额已满。",
    "details": [],
    "request_id": "f38d9d43de104f82a57b6397393f3418"
  }
}
```

非空 `details` 元素统一为 `{ "field": "body.title", "message": "必填。" }`，字段前缀为 `body`、`path`、`query` 或 `header`。业务错误通过全局异常处理器转换为约定格式。前端依据 `code` 处理，`message` 用于展示。

| HTTP | 错误码 | 触发条件 |
| --- | --- | --- |
| `401` | `UNAUTHENTICATED`、`INVALID_CREDENTIALS` | 令牌缺失、过期、无效或用户不存在。登录用户名或密码错误单独映射为 `INVALID_CREDENTIALS`。响应携带 `WWW-Authenticate: Bearer`。 |
| `403` | `FORBIDDEN`、`NOT_ENROLLED`、`TEACHER_INVITE_INVALID` | 角色、归属、选课或注册邀请码校验失败。 |
| `404` | `NOT_FOUND`、`COURSE_NOT_FOUND`、`ENROLLMENT_NOT_FOUND`、`MATERIAL_NOT_FOUND`、`QA_NOT_FOUND` | 路由、资源不存在或业务规定按资源不存在处理。 |
| `405` | `METHOD_NOT_ALLOWED` | HTTP 方法不支持，保留 `Allow` 响应头。 |
| `409` | `USERNAME_TAKEN`、`ALREADY_ENROLLED`、`COURSE_FULL`、`CAPACITY_BELOW_ENROLLED`、`COURSE_HAS_DEPENDENCIES`、`ENROLLMENT_CHANGED`、`QA_CONTEXT_CHANGED` | 唯一性冲突、课程约束或请求执行期间业务状态变化。学生资料写入阶段发现选课实例变化返回 `ENROLLMENT_CHANGED`。 |
| `412` | `STALE_REVISION` | 对象版本变化，请求方需刷新再编辑。 |
| `413` | `UPLOAD_TOO_LARGE` | 文件或整个 multipart 请求超过大小上限。 |
| `415` | `UNSUPPORTED_MEDIA_TYPE`、`UNSUPPORTED_FILE_TYPE` | API Content-Type 或文件类型不支持。 |
| `422` | `VALIDATION_ERROR`、`INVALID_FILE`、`FILE_CONTENT_LIMIT` | 输入、文件编码或 PDF 无效，提取为空，或超过页数、字符数及分块数限制。 |
| `428` | `REVISION_REQUIRED` | 缺少并发控制请求头。 |
| `429` | `RATE_LIMITED` | 登录频率、上传处理或问答并发达到限制，响应提供 `Retry-After`。 |
| `500` | `INTERNAL_ERROR` | 未识别的内部异常。 |
| `502` | `LLM_BAD_RESPONSE` | 上游成功返回但内容不满足约定。 |
| `503` | `DB_UNAVAILABLE`、`DB_BUSY`、`DB_OUTCOME_UNKNOWN`、`EMBEDDING_UNAVAILABLE`、`LLM_UNAVAILABLE` | 数据库不可用、事务冲突、写入结果不明确、Embedding 不可用、生成服务配置或上游错误。 |
| `504` | `LLM_TIMEOUT` | 生成服务连接或读取超时。 |

### 4.5 调用示例

```http
POST /api/v1/courses/12/questions HTTP/1.1
Authorization: Bearer <token>
Content-Type: application/json

{"question":"结合课件和我的笔记，解释 BCNF 与 3NF 的区别。"}
```

```http
HTTP/1.1 201 Created
Content-Type: application/json
Location: /api/v1/courses/12/questions/35

{
  "id": "35",
  "course_id": "12",
  "question": "结合课件和我的笔记，解释 BCNF 与 3NF 的区别。",
  "status": "answered",
  "answer": "BCNF 要求每个非平凡函数依赖的决定因素为超键。[1] 3NF 还允许依赖右侧为主属性。[2]",
  "model": "deepseek-flash",
  "citations": [
    {"n": 1, "course_id": "12", "material_id": "5", "chunk_id": "81", "title": "数据库范式课件", "visibility": "public", "page_number": 4},
    {"n": 2, "course_id": "12", "material_id": "9", "chunk_id": "96", "title": "我的数据库笔记", "visibility": "private", "page_number": null}
  ],
  "created_at": "2026-12-10T10:30:00Z"
}
```

## 5. 模块和函数接口

`app/api/` 按领域声明 FastAPI 路由和 Pydantic 请求模型，`app/services/` 实现业务规则，`app/repositories/` 存放参数化 SQL，`app/core/` 负责数据库、配置、认证及异常处理，`app/web/` 存放静态页面和脚本。路由只处理 HTTP 输入输出并调用对应服务函数。PyMySQL、文件解析和模型推理使用同步工作线程，避免长时间阻塞异步事件循环。数据库连接在同一线程内使用，不跨请求共享。

### 5.1 共享类型与底层函数

| 类型 | 定义 |
| --- | --- |
| `Actor` | `user_id: int`, `role: Literal["teacher", "student"]`，由认证依赖构造。 |
| `PageQuery` | `page: int`, `page_size: int`，按第 4 节校验。 |
| `CourseFilters` | `q: str \| None`, `teacher_id: int \| None`。 |
| `MaterialFilters` | `q: str \| None`, `visibility: Literal["public", "private"] \| None`。 |
| `FileInput` | `filename: str`, `content: bytes`，已完成 HTTP 体积限制的输入。 |
| `PreparedFile` | `filename: str`, `media_type: str`, `content: bytes`, `chunks: list[EmbeddedChunk]`。 |
| `EmbeddedChunk` | `ordinal: int`, `page_number: int \| None`, `text: str`, `embedding: list[float]`。 |
| `Download` | `filename: str`, `media_type: str`, `content: bytes`，由 HTTP 层生成下载头。 |
| `RetrievedChunk` | `chunk_id: int`, `material_id: int`, `material_revision: int`, `title: str`, `visibility: str`, `page_number: int \| None`, `text: str`, `distance: float`。 |
| `GeneratedAnswer` | `answer: str`, `model: str`, `cited_numbers: list[int]`。 |

以下 Python 签名是模块间的联调契约。`Connection` 代表 PyMySQL 连接。请求和响应模型名沿用第 4 节。为清晰起见，表内省略 `def`。

| 模块 | 函数签名 | 职责 |
| --- | --- | --- |
| `core/db.py` | `connection() -> ContextManager[Connection]` | 获取并释放短生命周期连接。 |
| `core/db.py` | `transaction(*, consistent_read: bool = False) -> ContextManager[Connection]` | 普通写事务使用 READ COMMITTED，一致性读取使用显式的只读一致性快照。退出时集中提交、回滚及映射数据库错误。 |
| `core/security.py` | `get_current_actor(...) -> Actor` | 验签并查询用户角色。 |
| `core/security.py` | `hash_password(password: str) -> str`、`verify_password(value: str, encoded: str) -> bool` | 生成和验证密码哈希。账号不存在时使用固定的伪哈希执行校验。 |
| `core/security.py` | `issue_access_token(user_id: int) -> str` | 按认证契约签发令牌。 |
| `repositories/courses.py` | `lock_course(conn: Connection, course_id: int) -> CourseRow` | `SELECT ... FOR UPDATE`，不存在时抛出 `COURSE_NOT_FOUND`。`CourseRow` 对应表字段。 |
| `repositories/enrollments.py` | `find_enrollment_id(conn: Connection, course_id: int, student_id: int) -> int \| None` | 获取当前选课实例，供选退课、资料和问答事务共享。 |
| `services/access.py` | `require_course_access(conn: Connection, actor: Actor, course_id: int) -> int \| None` | 校验本课教师或已选学生，学生返回当前选课 ID，教师返回 `None`。 |
| `services/files.py` | `prepare_file(file: FileInput) -> PreparedFile` | 校验文件、提取文本、分块及向量化，数据库事务之外调用。 |
| `services/embeddings.py` | `embed_texts(texts: Sequence[str]) -> list[list[float]]` | 复用已加载的 Embedding 模型，结果顺序与输入一致。 |
| `repositories/knowledge.py` | `search_chunks(conn: Connection, *, enrollment_id: int, student_id: int, course_id: int, embedding: Sequence[float], top_k: int) -> list[RetrievedChunk]` | 执行第 3.3 节的授权向量查询。 |
| `repositories/knowledge.py` | `validate_context(conn: Connection, *, actor: Actor, course_id: int, enrollment_id: int, sources: Sequence[SourceRef]) -> None` | 逐项验证选课、资料归属、版本及分块。`SourceRef` 由 `material_id`、`chunk_id`、`material_revision` 构成。失败抛出 `QA_CONTEXT_CHANGED`。写入发布阶段由调用方先锁课程。 |
| `services/generation.py` | `generate_answer(question: str, sources: Sequence[RetrievedChunk]) -> GeneratedAnswer` | 调用 DeepSeek、解析候选编号及映射上游异常。 |

### 5.2 HTTP 路由对应的服务函数

| 服务模块 | 函数签名 |
| --- | --- |
| `auth.py` | `register(data: RegisterIn) -> User`、`login(data: LoginIn) -> Token` |
| `users.py` | `get_profile(actor: Actor) -> User`、`update_profile(actor: Actor, data: ProfilePatch) -> User` |
| `courses.py` | `list_courses(actor: Actor, filters: CourseFilters, page: PageQuery) -> Page[Course]`、`get_course(actor: Actor, course_id: int) -> Course`、`create_course(actor: Actor, data: CourseCreate) -> Course` |
| `courses.py` | `update_course(actor: Actor, course_id: int, expected_revision: int, data: CoursePatch) -> Course`、`delete_course(actor: Actor, course_id: int, expected_revision: int) -> None`、`get_course_stats(actor: Actor, course_id: int) -> CourseStats` |
| `enrollments.py` | `list_enrollments(actor: Actor, page: PageQuery) -> Page[Enrollment]`、`get_enrollment(actor: Actor, course_id: int) -> Enrollment`、`enroll(actor: Actor, course_id: int) -> Enrollment`、`withdraw(actor: Actor, course_id: int) -> None` |
| `materials.py` | `list_materials(actor: Actor, course_id: int, filters: MaterialFilters, page: PageQuery) -> Page[Material]`、`get_material(actor: Actor, course_id: int, material_id: int) -> Material`、`download_material(actor: Actor, course_id: int, material_id: int) -> Download` |
| `materials.py` | `create_material(actor: Actor, course_id: int, title: str, file: FileInput) -> Material`、`update_material(actor: Actor, course_id: int, material_id: int, expected_revision: int, *, title: str \| None, file: FileInput \| None) -> Material`、`delete_material(actor: Actor, course_id: int, material_id: int, expected_revision: int) -> None` |
| `questions.py` | `ask(actor: Actor, course_id: int, data: AskIn) -> QA`、`list_questions(actor: Actor, course_id: int, page: PageQuery) -> Page[QAListItem]`、`get_question(actor: Actor, course_id: int, qa_id: int) -> QA` |
| `health.py` | `liveness() -> Health`、`readiness() -> Health` |

读取带授权的对象及下载内容时，应在同一 SQL 或同一读快照内完成授权和数据读取。仓储函数不得返回未经授权的文件字节或分块给路由。`None` 仅在内部表示某个更新字段被省略，HTTP 明确传入 `null` 时仍按第 4 节拒绝。

### 5.3 两人开发的跨模块契约

以下契约是 A、B 并行开发时必须共同遵循的接口。类型和函数名不得在各自模块中另行定义一份相似实现；需要调整时，先修改本规范并同步双方分支。

| 契约 | 负责人 | 定义与调用规则 |
| --- | --- | --- |
| `Actor` | A | 定义在 `app/core/security.py` 或 `app/core/models.py`，为不可变类型，字段为 `user_id: int` 和 `role: Literal["teacher", "student"]`。认证依赖 `get_current_actor(...) -> Actor` 从有效令牌解析用户 ID，并从 `users` 表读取角色。路由通过 FastAPI `Depends(get_current_actor)` 获得 `Actor`，业务服务不得接收未经认证的用户 ID 来代替身份。 |
| `transaction()` | A | 定义在 `app/core/db.py`，签名为 `transaction(*, consistent_read: bool = False) -> ContextManager[Connection]`。进入时提供一个请求专用的 PyMySQL 连接；正常退出时提交，异常退出时回滚，所有路径均关闭连接。`consistent_read=True` 建立只读一致性快照。调用方不得在上下文结束后继续使用连接。 |
| `require_course_access(...)` | B | 定义在 `app/services/access.py`，签名为 `require_course_access(conn: Connection, actor: Actor, course_id: int) -> int \| None`。教师仅在 `courses.teacher_id == actor.user_id` 时通过并返回 `None`；学生仅在存在匹配的 `enrollments` 记录时通过，并返回该记录的 `enrollments.id`。课程不存在抛出 `404 COURSE_NOT_FOUND`；课程存在但角色或归属不允许访问时按第 4 节权限语义抛出错误。若调用方正在执行写操作，必须先锁定课程行，再用同一连接调用本函数。A 已提供初始基线实现，B 可按资料与问答流程复核并维护。 |
| `find_enrollment_id(...)` | A | 定义在 `app/repositories/enrollments.py`，签名为 `find_enrollment_id(conn: Connection, course_id: int, student_id: int) -> int \| None`。只查该学生和课程的当前记录。A 的选课、退课服务和 B 的权限服务共用此查询语义。 |
| `lock_course(...)` | A | 定义在 `app/repositories/courses.py`，签名为 `lock_course(conn: Connection, course_id: int) -> CourseRow`，使用 `SELECT ... FOR UPDATE`。A、B 涉及该课程的选课、退课、资料写入或问答发布复核时，都先在当前事务中调用它。 |
| 路由挂载 | A | B 在 `app/api/materials.py` 和 `app/api/questions.py` 分别导出 `router`。A 在 `app/main.py` 将它们挂载到 `/api/v1`。B 不直接修改 `app/main.py`，需要新增路由时提交模块并在 PR 中列出待挂载对象。 |
| 演示数据 | A | A 在 `scripts/seed_demo.py` 提供至少一位教师、一位学生、一门课程，以及一条有效选课记录。第二位学生通过注册接口创建，用于验证学生间私有资料隔离。B 使用演示账号和课程联调。测试和服务逻辑不得假定数据库自增 ID 固定，须通过用户名、课程标题或选课查询取得 ID。 |
| 迁移依赖 | A、B | A 维护 `migrations/001_core.sql`，创建 `users`、`courses`、`enrollments`。B 维护 `migrations/002_knowledge.sql`，创建 `materials`、`material_chunks`、`qa_logs`。第二个迁移依赖第一个迁移完成，初始化程序按编号顺序执行。 |

B 的 `require_course_access()` 在调用服务的事务连接内运行。资料上传、修改、删除在解析和向量生成之后重新锁课并复核当前身份和选课记录，防止处理期间退课的旧请求写入资料。问答在调用模型前后分别使用规范第 3.3 节定义的授权和来源复核流程。

### 5.4 文件所有权与集成边界

| 成员 | 独立维护的文件 | 对外提供或消费的内容 |
| --- | --- | --- |
| A | `app/core/`、账号/课程/选课 API、services、repositories、`migrations/001_core.sql`、`scripts/seed_demo.py`、基础页面（登录/课程目录/我的课程/课程详情） | 提供 `Actor`、`get_current_actor`、`transaction`、`connection`、`lock_course`、`find_enrollment_id` 和可重复的演示数据。 |
| B | `app/api/materials.py`、`app/api/questions.py`、资料/问答 services、repositories、`app/services/access.py`、文件与 Embedding 模块、`migrations/002_knowledge.sql`、资料及问答页面（`materials`、`questions`） | 消费 A 的认证、事务和课程表契约；导出两个 `router`；负责资料权限与 RAG 的完整流程，并在集成时补充 `app/web/` 中的资料/问答入口及路由。 |
| 共同评审 | `PROJECT_SPEC.md`、`app/web/routes.py`、依赖和迁移执行顺序 | 任一共享接口、数据库字段或错误语义变更必须同步更新本文件和对应实现。 |

`app/main.py` 由 A 独占维护以避免并行冲突。A 集成 B 的路由时应加入 `from .api import materials, questions`，并分别调用 `app.include_router(..., prefix="/api/v1")`。A 完成演示种子后通知 B 使用的用户名和课程标题；不得把真实账号密码、JWT 密钥或真实 API 密钥写入 Git（演示脚本仅可使用公开占位口令）。

## 6. 页面、运行与维护约定

### 6.1 页面流程

| 页面 | 路径 | 行为 |
| --- | --- | --- |
| 登录与注册 | `/` | 支持两种角色，登录后进入课程目录，个人资料操作从导航进入。 |
| 课程目录 | `/courses` | 显示筛选和分页。教师可建课，学生可选课及进入已选列表。 |
| 已选课程 | `/my-courses` | 学生查看本人选课，并可进入资料及问答页面。 |
| 课程详情 | `/courses/{course_id}` | 本课教师编辑、删除及查看统计。学生选课或退课。资料入口随权限展示。 |
| 资料 | `/courses/{course_id}/materials` | 教师管理公共资料，学生查看公共资料并管理本人笔记。下载用带令牌的 `fetch` 获取文件后触发保存。 |
| 课程问答 | `/courses/{course_id}/questions` | 输入问题、展示生成状态和来源、查看历史。引用可进入资料页并定位对应资料。 |

前端统一封装 `apiFetch(path, options)`。`401` 清理本地会话并回到登录页。`412` 提示重新获取当前版本。提交过程中禁用重复点击。对选课、退课和资料写入，按照接口成功结果刷新页面状态。课程或身份切换时清空当前问答状态并取消旧视图请求。标题、文件名、问答文本和引用均用安全 DOM API 渲染，禁止将资料内容或模型输出赋给 `innerHTML`。

### 6.2 配置和交付运行方式

| 配置 | 约定 |
| --- | --- |
| `SEEKDB_PATH` | 数据目录，默认 `./data/seekdb`，位于 WSL Linux 文件系统。 |
| `SEEKDB_DATABASE` | 数据库名，默认 `seekcourse`。 |
| `JWT_SECRET` | 至少 32 字节随机密钥。 |
| `TEACHER_INVITE_CODE` | 教师注册邀请码。 |
| `EMBEDDING_MODEL` | 默认 `BAAI/bge-small-zh-v1.5`。 |
| `EMBEDDING_MODEL_REVISION` | 联调验证后固定的模型版本。 |
| `DEEPSEEK_API_KEY` | 服务端生成凭证。为空时问答生成返回 `LLM_UNAVAILABLE`，选课及资料等业务仍可访问。 |
| `DEEPSEEK_BASE_URL` | 默认 `https://api.deepseek.com`。 |
| `DEEPSEEK_MODEL` | 模型名，默认 `deepseek-flash`。 |

用 `requirements.txt` 固定经过验证的依赖及嵌入式引擎版本，用 `.env.example` 描述配置并提供占位值。`python -m scripts.init_db` 初始化空库及迁移，`python -m scripts.seed_demo` 导入公开的演示数据，再用 `uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1` 启动。初始化脚本不得清空已有数据库，种子脚本重复运行应跳过已导入记录。测试必须使用独立临时库。DDL 迁移独立于请求，由迁移版本记录标记完成，缺失版本时就绪检查失败。

演示前预下载 Embedding 模型，锁定并本地提供页面所需 CSS。启动时打开数据库运行时，关闭时先释放连接再关闭运行时。备份和恢复使用停机数据目录复制，并至少演练一次恢复后选课、资料和向量内容仍可读取。`.env`、数据库目录和模型缓存不得提交到仓库。

### 6.3 非功能要求

| 编号 | 要求 | 验收方法 |
| --- | --- | --- |
| `NFR-01` | SQL 全部参数化。密码哈希、文件内容和 LLM 密钥只经必要的业务路径使用。 | 检查 SQL 参数绑定、响应模型及日志。 |
| `NFR-02` | 记录请求 ID、路由模板、结果状态、耗时和已识别错误码。日志不落令牌、密码、文件文本、完整问题或模型上下文。 | 用失败请求核对日志及响应中的请求 ID。 |
| `NFR-03` | 同一来源地址登录最多 10 次/分钟，超过限制返回 `429`。同一账号同时最多 1 个问答和 1 个上传或替换文件请求，全局问答和文件处理各最多 2 个并发请求。 | 调用超额请求并检查错误码和 `Retry-After`。单 worker 内计数，进程重启时重置。 |
| `NFR-04` | 小组演示规模按至少 100 个课程、200 个资料、5000 个分块准备性能样本。目标为普通课程查询 P95 不超过 500 ms，模型预热后本地检索阶段 P95 不超过 2 s。 | 在记录了 CPU、内存、数据量和并发数的环境中各执行至少 30 次。生成耗时单独记录。 |
| `NFR-05` | 上游模型故障时课程业务仍可用。失败上传保留旧资料，失败问答不产生成功记录。 | 注入模型错误、读取超时及写入失败，检查响应和数据库。 |
| `NFR-06` | 演示主持机仅监听回环地址。若部署到网络环境，须由 HTTPS 入口提供服务并限制数据库目录的访问权限。 | 检查启动参数、证书和数据目录权限。 |

## 7. 测试与验收追踪

自动化用例分为纯函数测试、真实 SeekDB 集成测试和 HTTP 契约测试。并发事务必须用不同数据库连接。模型调用使用可控替身验证输入和失败分支，并单独用真实模型录制问答效果。权限验证除了检查 HTTP 响应，还要断言传入生成服务的上下文没有包含私有哨兵文本。

| 用例 | 关联需求 | 场景及通过标准 |
| --- | --- | --- |
| `AT-01` | `FR-01` | 注册两角色并登录。教师邀请码错误、重复用户名、令牌过期和错误角色分别返回契约规定的状态及错误码。 |
| `AT-02` | `FR-02`, `FR-06` | 建课并按标题、教师检索。准备多条选课及公共、私有资料，统计与 SQL 手工计数一致，私有笔记排除在公共资料计数之外。 |
| `AT-03` | `FR-03` | 容量为 1 时两个学生同时选课，恰有一次成功。重复选课拒绝，退课后计数归零，重复退课保持零。 |
| `AT-04` | `FR-03`, `NFR-05` | 在插入选课记录后模拟事务内失败，选课记录和人数都回滚。修改容量低于当前人数返回 `409`。 |
| `AT-05` | `FR-04`, `FR-05` | 分别上传课件和学生笔记，确认列表、详情、下载、编辑、删除逐项执行角色和归属校验。跨课资料 ID 与不可见资料 ID 返回 `404`。 |
| `AT-06` | `FR-04`, `FR-05` | 超限、格式错误、不可解析、空文本、Embedding 失败均返回约定错误。原文件、资料行和分块数量符合原状态。 |
| `AT-07` | `FR-04`, `FR-05`, `FR-07` | 文件替换后新内容可检索，旧分块消失。模拟插入新分块失败时旧文件和旧分块完整保留。陈旧版本写入返回 `412`。 |
| `AT-08` | `FR-07` | 用包含相近内容与不同哨兵词的教师课件和两名学生笔记提问。每个学生只得到公共资料和本人笔记，引用 ID 可查。零候选时没有 LLM 调用。 |
| `AT-09` | `FR-08` | 退课后访问资料、下载、问答和历史均被拦截。重新选课后可读旧笔记，旧问答 ID 不可访问。 |
| `AT-10` | `FR-07`, `FR-08` | 暂停生成服务，在生成期间退课、修改或删除来源，恢复后返回 `QA_CONTEXT_CHANGED`，且没有新增成功记录。包括退课后立即重选的情况。 |
| `AT-11` | `FR-08` | 删除一份已用资料，之后的检索无该资料。已有回答详情返回 `QA_CONTEXT_CHANGED`，包括该资料曾送入模型但未显式引用的情况。 |
| `AT-12` | `NFR-02`, `NFR-03`, `NFR-05` | 模拟 DeepSeek 超时及非法引用，检查错误、限流、请求日志及普通业务可用性。 |
| `AT-13` | `FR-09` | 新目录初始化、导入演示数据、关闭并重启，完整重放注册、选课、资料和问答流程。归档 SQL 结果、索引计划及演示截图。 |

验收记录使用 `用例编号 / 环境 / 前置数据 / 操作 / 预期 / 实际 / 证据 / 执行人`。失败的用例修复后重跑，并保留与核心数据库操作、权限和检索有关的测试结果。


## 9. Git 协作规范

- `main` 始终保持可启动，禁止直接向 `main` 推送功能提交。每项任务从最新 `main` 建立短期分支，完成后通过本地合并请求流程或两人互审后合并。
- 分支名采用 `feat/<area>-<short-name>`、`fix/<area>-<short-name>`、`docs/<short-name>`、`chore/<short-name>`。area 使用 `auth`、`courses`、`materials`、`qa`、`db` 等模块名。
- 提交标题使用 `<type>(<scope>): <中文短句>`，type 使用 `feat`、`fix`、`docs`、`refactor`、`test`、`chore`。例如 `feat(courses): 实现容量事务选课`。一次提交聚焦一个可审阅目标，不提交 `.env`、数据目录、模型缓存、令牌或密钥。
- 合并前执行相关格式检查和模块验证，保证应用启动。SQL 或接口发生变化时，同一变更必须更新迁移、接口说明及关联验收用例。未经评审的规范变更不能作为修改实现的依据。
- PR 描述包含需求编号、行为变化、关联迁移、验证方式和已知限制。另一位成员检查事务边界、授权范围、参数化 SQL、错误契约和测试结果后批准合并。
- 避免两人同时修改同一文件。文件所有权、共享函数签名、迁移和演示数据责任按第 5.3、5.4 节执行。共享契约更新由提出方同时调整本文档并通知对方。
- 合并使用普通合并提交，保留双方提交历史。出现冲突由目标文件负责人解决，另一人复核。不要用强推覆盖对方提交。

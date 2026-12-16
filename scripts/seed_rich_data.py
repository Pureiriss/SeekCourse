from __future__ import annotations

import io
import json
from collections.abc import Sequence
from typing import Any

from app.core.config import get_settings
from app.core.db import Database
from app.core.migrations import apply_migrations
from app.core.security import hash_password
from app.repositories import courses as course_repo
from app.repositories import enrollments as enrollment_repo
from app.repositories import knowledge as knowledge_repo
from app.repositories import materials as material_repo
from app.repositories import users as user_repo
from app.services.embeddings import embed_texts
from app.services.files import prepare_file
from app.services.types import EmbeddedChunk, FileInput, PreparedFile

DEMO_PASSWORD = "demo-password"

TEACHERS: tuple[tuple[str, str], ...] = (
    ("demo_teacher", "演示教师"),
    ("teacher_chen", "陈明远教授"),
    ("teacher_lin", "林知行副教授"),
    ("teacher_wang", "王若曦老师"),
    ("teacher_zhao", "赵启明老师"),
    ("teacher_zhou", "周思齐教授"),
)

STUDENTS: tuple[tuple[str, str], ...] = (
    ("demo_student", "演示学生"),
    ("demo_student2", "协作测试学生"),
    *[
        (f"student_{idx:02d}", f"学生{idx:02d}")
        for idx in range(1, 16)
    ],
)

FLAGSHIP_COURSES: tuple[tuple[str, str, str, int], ...] = (
    ("demo_teacher", "数据库系统", "关系模型、SQL 优化、事务隔离级别、锁机制与向量索引。", 60),
    ("demo_teacher", "操作系统", "进程与线程调度、虚拟内存分页、文件系统与并发同步。", 50),
    ("demo_teacher", "数据结构", "线性表、平衡树、B+ 树、图算法与经典排序实现。", 55),
    ("teacher_chen", "分布式系统", "共识算法 Raft/Paxos、分布式事务、一致性模型与容错设计。", 45),
    ("teacher_chen", "数据库内核实现", "存储引擎、缓冲池、WAL 日志、MVCC 与 HNSW 近似最近邻索引。", 40),
    ("teacher_lin", "大语言模型应用开发", "Prompt 工程、Embedding 检索、RAG 架构设计、引用溯源与评估。", 80),
    ("teacher_lin", "机器学习导论", "线性回归、逻辑回归、支持向量机、决策树与模型正则化。", 70),
    ("teacher_wang", "计算机网络", "TCP 拥塞控制、HTTP/2 与 TLS 握手、路由协议与 DNS 解析。", 65),
    ("teacher_wang", "信息安全基础", "对称与非对称加密、Argon2id 口令哈希、JWT 验签与访问控制。", 50),
    ("teacher_zhao", "编译原理", "词法分析、LL/LR 语法分析、中间代码生成与寄存器分配。", 40),
    ("teacher_zhao", "软件工程实践", "领域分层、接口契约设计、自动化测试与持续集成流程。", 60),
    ("teacher_zhou", "算法设计与分析", "动态规划、贪心策略、网络流与近似算法复杂度分析。", 75),
    ("teacher_zhou", "计算机组成原理", "指令集架构、流水线冒险、Cache 一致性与总线传输。", 55),
    ("teacher_chen", "嵌入式数据引擎实践", "SeekDB 嵌入式部署、连接管理、只读快照与向量混合检索。", 35),
    ("teacher_wang", "人工智能原理", "启发式搜索、贝叶斯推理、神经网络反向传播与表示学习。", 60),
)

_TOPIC_DOMAINS: tuple[str, ...] = (
    "云计算架构",
    "图计算与知识图谱",
    "并行程序设计",
    "数值分析方法",
    "现代前端工程",
    "系统性能调优",
    "形式化验证",
    "容器与微服务",
    "数据挖掘导论",
    "实时流处理",
)

FLAGSHIP_PUBLIC_MATERIALS: dict[str, list[tuple[str, str, str]]] = {
    "数据库系统": [
        (
            "第一章：关系范式与 BCNF",
            "01_normalization.md",
            """# 关系规范化与范式分解

## 1. 函数依赖与超键
在关系模式 R(U) 中，若属性集 X 的值唯一决定属性集 Y 的值，记作 X -> Y。
当 X 包含 R 的候选键时，X 是关系 R 的超键。

## 2. 第三范式（3NF）
若关系模式 R 中的每一个非平凡函数依赖 X -> Y，要么 X 是超键，要么 Y 的每个属性都是主属性（包含在某个候选键中），则 R 满足 3NF。
3NF 允许主属性对非主属性或部分键的依赖存在，能够同时保持无损连接性和函数依赖保持性。

## 3. BCNF（Boyce-Codd 范式）
BCNF 是 3NF 的加强形式：对于 R 中每一个非平凡函数依赖 X -> Y，决定因素 X 必须是超键。
换言之，BCNF 不允许依赖右侧出现“由非超键决定的主属性”。消除这种依赖后可以彻底消除插入、更新和删除异常，但极少数情况下可能无法保持全部函数依赖。
""",
        ),
        (
            "第二章：事务隔离级别与并发锁控制",
            "02_transactions.txt",
            """事务 ACID 与隔离级别要点：
1. 写事务推荐使用 READ COMMITTED 隔离级别，并在更新同一聚合根（如课程 courses 行）前通过 SELECT ... FOR UPDATE 获取行锁，防止超卖和幻写。
2. 多语句分页与汇总统计使用 REPEATABLE READ 配合 START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT，确保列表数据与 COUNT(*) 总数读取同一一致性快照。
3. 乐观并发控制可以通过版本号 revision 字段与 X-Expected-Revision 请求头实现，更新语句附带 WHERE id = %s AND revision = %s，影响行数不为 1 时返回 412 STALE_REVISION。
4. 遇到锁等待超时（1205）或死锁（1213）时应回滚事务并向调用方返回 503 DB_BUSY。
""",
        ),
        (
            "第三章：SQL 索引与执行计划基础",
            "03_indexes_and_sql.md",
            """# 索引设计与查询优化

- **联合索引与最左前缀原则**：如 `enrollments` 上建立 `UNIQUE (student_id, course_id)` 和 `(course_id, student_id)`，可以同时高效支撑学生个人课表查询与按课程统计选课人数。
- **模糊匹配安全处理**：对用户输入的关键字进行 LIKE 包含查询时，必须对 `%`、`\\` 和 `_` 进行转义并配合参数化 SQL，防止通配符注入。
- **向量混合检索**：在 `material_chunks` 上建立 `VECTOR(512)` 列与 HNSW/L2 向量索引，在 SQL 中将课程权限、可见性与选课实例过滤绑定到同一条 `L2_DISTANCE(embedding, %s)` 查询中，避免先召回再过滤导致的数据越权泄露。
""",
        ),
    ],
    "操作系统": [
        (
            "进程调度与虚拟内存分页",
            "01_os_scheduling_vm.md",
            """# 进程调度与虚拟内存

## 调度策略
- 先来先服务（FCFS）、最短作业优先（SJF）、时间片轮转（RR）与多级反馈队列（MLFQ）。
- MLFQ 通过动态调整进程优先级，兼顾交互式任务的低响应延迟与批处理任务的高吞吐量。

## 虚拟内存与 TLB
- 页表将虚拟页号映射为物理页框号，配合快表（TLB）加速地址转换。
- 发生缺页中断时，操作系统按 LRU 或 Clock 页面置换算法选择淘汰页框并从磁盘换入目标页。
""",
        ),
        (
            "并发同步原语与死锁预防",
            "02_concurrency_sync.txt",
            """互斥锁（Mutex）、信号量（Semaphore）与条件变量（Condition Variable）是内核与用户态并发控制的核心原语。
死锁产生的四个必要条件：互斥条件、占有且等待、不可抢占、循环等待。
工程中常通过统一加锁顺序（Lock Ordering）破坏循环等待条件，例如在数据库事务中规定涉及同一课程的写操作必须先锁定 courses 主行，再访问 enrollments 或 materials 行。
""",
        ),
    ],
    "数据结构": [
        (
            "B+ 树与红黑树对比讲义",
            "01_trees_bplustree.md",
            """# B+ 树与平衡二叉搜索树

- **红黑树**：内存中常用的自平衡二叉搜索树，保证最长路径不超过最短路径的两倍，查找、插入、删除时间复杂度均为 O(log N)。
- **B+ 树**：面向磁盘与页式存储的多路平衡搜索树，所有记录指针都存放在叶子节点且叶子节点间通过双向链表串联，非常适合范围查询与数据库主键索引。
""",
        ),
    ],
    "大语言模型应用开发": [
        (
            "RAG 检索增强生成与引用溯源规范",
            "01_rag_architecture.md",
            """# RAG 系统工程设计

1. **文档切块策略**：按向量模型分词器（如 `BAAI/bge-small-zh-v1.5`）切分为最大 384 token、重叠 64 token 的语义片段，保留 PDF 页码以便来源定位。
2. **权限前置过滤**：检索 SQL 必须同时校验选课状态、课程归属和资料可见性（公共课件或本人私有笔记），绝不允许未授权文本进入大模型上下文。
3. **上下文防漂移**：外部模型调用耗时较长，必须在调用前与入库前分别锁课程复核来源版本号与选课记录，若期间资料被修改或学生退课则丢弃结果并返回 `409 QA_CONTEXT_CHANGED`。
""",
        ),
    ],
    "机器学习导论": [
        (
            "梯度下降、正则化与交叉熵损失",
            "01_ml_fundamentals.md",
            """# 监督学习基础

- 逻辑回归使用 Sigmoid 函数输出概率估计，并采用二元交叉熵作为目标函数。
- L2 正则化（Weight Decay）通过惩罚过大权重缓解过拟合；L1 正则化倾向于产生稀疏权重。
- 在检索与表示学习中，对向量执行 L2 归一化（normalize_embeddings=True）后，欧氏距离 L2_DISTANCE 与余弦相似度呈单调等价关系。
""",
        ),
    ],
    "计算机网络": [
        (
            "TCP 可靠传输与拥塞控制",
            "01_tcp_congestion.md",
            """# TCP 拥塞控制机制

TCP 通过慢启动（Slow Start）、拥塞避免（Congestion Avoidance）、快重传与快恢复（Fast Recovery）四个阶段动态调节拥塞窗口 cwnd，在避免网络崩溃的同时最大化链路利用率。
""",
        ),
    ],
}

DEMO_STUDENT_NOTES: dict[str, list[tuple[str, str, str]]] = {
    "数据库系统": [
        (
            "我的数据库范式对比笔记",
            "my_bcnf_notes.md",
            """# 个人复习：BCNF 与 3NF 的本质区别

考试高频考点总结（个人助记）：
1. 在 BCNF 中，只要存在非平凡函数依赖 X -> Y，X 就必须包含候选键（即 X 必须是超键）。
2. 在 3NF 中，如果 X 不是超键，只要 Y 是主属性（某个候选键的一部分），该依赖依然被允许。
3. 记住结论：所有满足 BCNF 的关系一定满足 3NF，但满足 3NF 的关系不一定满足 BCNF。
""",
        ),
        (
            "SeekDB 实验与事务错题整理",
            "seekdb_lab_mistakes.txt",
            """个人实验踩坑记录：
- 在 READ COMMITTED 下如果不先执行 SELECT ... FOR UPDATE 锁定课程行，两个并发选课请求可能同时读到 remaining_capacity = 1 而导致超容量。
- 退课后私有笔记会保留在数据库中，重新选课时可以恢复访问私有笔记，但之前的问答日志随旧选课记录一起被级联删除，无法再通过旧 qa_id 访问。
""",
        ),
    ],
    "大语言模型应用开发": [
        (
            "RAG 引用校验学习笔记",
            "my_rag_notes.md",
            """# RAG 输出校验要点

- 模型必须返回合法 JSON 对象 `{"answer": "..."}`，正文必须包含至少一个 `[n]` 引用编号，且不能引用不存在的编号。
- 哪怕某个检索分块没有被回答显式引用，只要它曾作为 context_sources 发送给模型，一旦该资料被删除或修改，查看历史问答详情时也必须返回 409 QA_CONTEXT_CHANGED。
""",
        ),
    ],
}


def _build_pdf_bytes(lines: Sequence[str]) -> bytes:
    """Create a valid single-page PDF containing selectable ASCII/Latin-1 text."""
    stream_lines = ["BT", "/F1 12 Tf", "56 740 Td", "16 TL"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            stream_lines.append(f"({escaped}) Tj")
        else:
            stream_lines.append(f"T* ({escaped}) Tj")
    stream_lines.append("ET")
    stream = "\n".join(stream_lines).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [4 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        (
            f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
    xref = buf.tell()
    buf.write(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return buf.getvalue()


def _find_material_by_title(
    conn: Any, *, course_id: int, owner_id: int, title: str
) -> int | None:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT id FROM materials
            WHERE course_id = %s AND owner_id = %s AND title = %s
            LIMIT 1
            """,
            (course_id, owner_id, title),
        )
        row = cursor.fetchone()
    return int(row["id"]) if row else None


def _ensure_enrollment(conn: Any, *, course_id: int, student_id: int) -> int | None:
    existing = enrollment_repo.find_enrollment_id(conn, course_id, student_id)
    if existing is not None:
        return existing
    course = course_repo.lock_course(conn, course_id)
    if int(course["enrolled_count"]) >= int(course["capacity"]):
        return None
    enrollment_id = enrollment_repo.insert_enrollment(
        conn, course_id=course_id, student_id=student_id
    )
    enrollment_repo.increment_enrolled_count(conn, course_id)
    return enrollment_id


def _build_bulk_paragraphs(course_title: str, material_index: int) -> list[str]:
    base_topics = [
        "体系结构与分层抽象设计原则",
        "存储布局、内存管理与缓冲池策略",
        "并发控制、锁粒度与无锁数据结构",
        "索引结构、查询计划与代价估计模型",
        "向量表示、相似度度量与近似最近邻检索",
        "容错机制、日志恢复与一致性快照语义",
        "接口契约、参数化校验与故障隔离边界",
        "基准测试方法、P95 延迟分析与性能调优",
    ]
    chunks: list[str] = []
    for ordinal in range(26):
        topic = base_topics[ordinal % len(base_topics)]
        chunks.append(
            f"《{course_title}》学习资料第 {material_index} 讲 · 章节 {ordinal + 1}：{topic}。"
            f"本节阐述 {course_title} 在真实工程系统中的核心原理、边界条件、复杂度权衡及实践注意事项，"
            f"涵盖事务隔离、数据一致性校验、索引命中分析与常见误区排查（编号 {material_index}-{ordinal + 1}）。"
        )
    return chunks


def seed_into_database(database: Database) -> dict[str, int]:
    password_digest = hash_password(DEMO_PASSWORD)

    # 1. Users
    users_by_name: dict[str, int] = {}
    with database.transaction() as conn:
        for username, display_name in TEACHERS:
            row = user_repo.find_by_username(conn, username)
            if row is None:
                row = user_repo.insert_user(
                    conn,
                    username=username,
                    display_name=display_name,
                    password_hash=password_digest,
                    role="teacher",
                )
            users_by_name[username] = int(row["id"])

        for username, display_name in STUDENTS:
            row = user_repo.find_by_username(conn, username)
            if row is None:
                row = user_repo.insert_user(
                    conn,
                    username=username,
                    display_name=display_name,
                    password_hash=password_digest,
                    role="student",
                )
            users_by_name[username] = int(row["id"])

    # 2. Courses (>= 105 courses total)
    courses_by_title: dict[str, tuple[int, int]] = {}  # title -> (course_id, teacher_id)
    teacher_usernames = [name for name, _ in TEACHERS]
    all_course_specs: list[tuple[str, str, str, int]] = list(FLAGSHIP_COURSES)
    for idx in range(1, 91):
        t_name = teacher_usernames[(idx - 1) % len(teacher_usernames)]
        domain = _TOPIC_DOMAINS[(idx - 1) % len(_TOPIC_DOMAINS)]
        title = f"{domain}专题 {idx:02d}"
        desc = (
            f"面向本科与研究生综合实验的{domain}课程（第 {idx:02d} 期），"
            "包含系统原理讲解、实验指导与课后检索练习。"
        )
        all_course_specs.append((t_name, title, desc, 30 + (idx % 5) * 10))

    with database.transaction() as conn:
        for t_name, title, desc, cap in all_course_specs:
            teacher_id = users_by_name[t_name]
            existing = course_repo.find_by_teacher_title(conn, teacher_id, title)
            if existing is None:
                cid = course_repo.insert_course(
                    conn,
                    teacher_id=teacher_id,
                    title=title,
                    description=desc,
                    capacity=cap,
                )
            else:
                cid = int(existing["id"])
            courses_by_title[title] = (cid, teacher_id)

    # 3. Enrollments
    demo_student_id = users_by_name["demo_student"]
    demo_student2_id = users_by_name["demo_student2"]
    demo_enrolled_titles = (
        "数据库系统",
        "操作系统",
        "数据结构",
        "计算机网络",
        "机器学习导论",
        "大语言模型应用开发",
    )
    demo_enrollment_ids: dict[str, int] = {}

    with database.transaction() as conn:
        for title in demo_enrolled_titles:
            cid, _ = courses_by_title[title]
            demo_enrollment_ids[title] = _ensure_enrollment(
                conn, course_id=cid, student_id=demo_student_id
            )

        # Second student enrolled in 数据库系统 for isolation testing
        db_cid, _ = courses_by_title["数据库系统"]
        _ensure_enrollment(conn, course_id=db_cid, student_id=demo_student2_id)

        # Distribute other students across flagship & catalog courses
        course_list = list(courses_by_title.values())
        for s_idx in range(1, 16):
            sid = users_by_name[f"student_{s_idx:02d}"]
            for offset in range(4):
                cid, _ = course_list[(s_idx * 5 + offset) % len(course_list)]
                _ensure_enrollment(conn, course_id=cid, student_id=sid)

    # 4. Flagship materials (parsed & embedded with real BAAI/bge-small-zh-v1.5)
    flagship_items: list[tuple[int, int, str, str, FileInput]] = []
    for title, items in FLAGSHIP_PUBLIC_MATERIALS.items():
        cid, tid = courses_by_title[title]
        for mat_title, filename, body in items:
            flagship_items.append(
                (
                    cid,
                    tid,
                    "public",
                    mat_title,
                    FileInput(filename=filename, content=body.encode("utf-8")),
                )
            )

    # Real PDF slide deck inside 数据库系统
    db_cid, db_tid = courses_by_title["数据库系统"]
    pdf_bytes = _build_pdf_bytes(
        [
            "SeekCourse Lecture 04: MVCC & HNSW Vector Index",
            "1. READ COMMITTED locks parent course row via SELECT FOR UPDATE.",
            "2. Snapshot reads use REPEATABLE READ WITH CONSISTENT SNAPSHOT.",
            "3. Vector search joins enrollments and materials in one SQL query.",
            "4. L2_DISTANCE(mc.embedding, query_vec) ranks top 8 chunks.",
        ]
    )
    flagship_items.append(
        (
            db_cid,
            db_tid,
            "public",
            "第四章：MVCC 与向量索引英文讲义（PDF）",
            FileInput(filename="04_mvcc_hnsw.pdf", content=pdf_bytes),
        )
    )

    # Private notes for demo_student
    for title, notes in DEMO_STUDENT_NOTES.items():
        cid, _ = courses_by_title[title]
        for mat_title, filename, body in notes:
            flagship_items.append(
                (
                    cid,
                    demo_student_id,
                    "private",
                    mat_title,
                    FileInput(filename=filename, content=body.encode("utf-8")),
                )
            )

    # Private note for demo_student2 (isolation sentinel)
    flagship_items.append(
        (
            db_cid,
            demo_student2_id,
            "private",
            "协作学生私密笔记（隔离测试）",
            FileInput(
                filename="student2_private.txt",
                content=(
                    "STUDENT2_PRIVATE_SENTINEL: 这是第二位学生的私有数据库笔记，"
                    "仅本人检索可见，demo_student 绝对不可见。"
                ).encode(),
            ),
        )
    )

    with database.transaction() as conn:
        for cid, owner_id, visibility, mat_title, file_input in flagship_items:
            if _find_material_by_title(conn, course_id=cid, owner_id=owner_id, title=mat_title) is not None:
                continue
            prepared = prepare_file(file_input)
            mid = material_repo.insert_material(
                conn,
                course_id=cid,
                owner_id=owner_id,
                visibility=visibility,
                title=mat_title,
                prepared=prepared,
            )
            material_repo.insert_chunks(conn, material_id=mid, chunks=prepared.chunks)

    # 5. Bulk scale materials & chunks to exceed NFR-04 (>= 200 materials, >= 5000 chunks)
    catalog_specs = [
        (title, cid, tid)
        for title, (cid, tid) in courses_by_title.items()
        if title not in ("计算机网络",)  # keep at least one enrolled course or empty course if desired
    ]
    # Ensure we insert ~200 bulk materials x 26 chunks = 5200 chunks
    pending_bulk: list[tuple[int, int, str, str, bytes, list[str]]] = []
    with database.connection() as conn:
        for m_idx in range(1, 201):
            c_title, cid, tid = catalog_specs[(m_idx - 1) % len(catalog_specs)]
            mat_title = f"{c_title}·扩展讲义 #{m_idx:03d}"
            if _find_material_by_title(conn, course_id=cid, owner_id=tid, title=mat_title) is not None:
                continue
            chunk_texts = _build_bulk_paragraphs(c_title, m_idx)
            raw_bytes = "\n\n".join(chunk_texts).encode("utf-8")
            pending_bulk.append(
                (cid, tid, mat_title, f"lecture_{m_idx:03d}.md", raw_bytes, chunk_texts)
            )

    if pending_bulk:
        print(f"Encoding {len(pending_bulk)} scale materials ({len(pending_bulk) * 26} chunks)...")
        batch_size = 20  # 20 * 26 = 520 texts per batch
        for start in range(0, len(pending_bulk), batch_size):
            group = pending_bulk[start : start + batch_size]
            flat_texts = [text for item in group for text in item[5]]
            vectors = embed_texts(flat_texts)
            vec_cursor = 0
            with database.transaction() as conn:
                for cid, tid, mat_title, filename, raw_bytes, chunk_texts in group:
                    count = len(chunk_texts)
                    chunk_vecs = vectors[vec_cursor : vec_cursor + count]
                    vec_cursor += count
                    embedded = [
                        EmbeddedChunk(
                            ordinal=ordinal,
                            page_number=None,
                            text=text,
                            embedding=vec,
                        )
                        for ordinal, (text, vec) in enumerate(
                            zip(chunk_texts, chunk_vecs, strict=True)
                        )
                    ]
                    prepared = PreparedFile(
                        filename=filename,
                        media_type="text/markdown; charset=utf-8",
                        content=raw_bytes,
                        chunks=embedded,
                    )
                    mid = material_repo.insert_material(
                        conn,
                        course_id=cid,
                        owner_id=tid,
                        visibility="public",
                        title=mat_title,
                        prepared=prepared,
                    )
                    material_repo.insert_chunks(conn, material_id=mid, chunks=embedded)

    # 6. Seed realistic QA history for demo_student in 数据库系统
    db_enrollment_id = demo_enrollment_ids["数据库系统"]
    if db_enrollment_id is not None:
        with database.transaction() as conn:
            existing_qa = knowledge_repo.count_qa_logs(conn, enrollment_id=db_enrollment_id)
            if existing_qa == 0:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT mc.id AS chunk_id, mc.material_id, m.revision AS material_revision,
                               m.title, m.visibility
                        FROM material_chunks AS mc
                        JOIN materials AS m ON m.id = mc.material_id
                        WHERE m.course_id = %s
                          AND (m.visibility = 'public' OR (m.visibility = 'private' AND m.owner_id = %s))
                        ORDER BY m.id ASC, mc.ordinal ASC
                        """,
                        (db_cid, demo_student_id),
                    )
                    all_visible = list(cursor.fetchall())

                pub_chunks = [r for r in all_visible if r["visibility"] == "public"]
                priv_chunks = [r for r in all_visible if r["visibility"] == "private"]

                if pub_chunks and priv_chunks:
                    c1, c2 = pub_chunks[0], priv_chunks[0]
                    sources = [
                        {
                            "material_id": int(item["material_id"]),
                            "chunk_id": int(item["chunk_id"]),
                            "material_revision": int(item["material_revision"]),
                        }
                        for item in (c1, c2)
                    ]
                    knowledge_repo.insert_qa_log(
                        conn,
                        enrollment_id=db_enrollment_id,
                        question="结合课程讲义与我的笔记，解释 BCNF 与 3NF 的区别。",
                        status="answered",
                        answer=(
                            "BCNF 要求关系模式中的每一个非平凡函数依赖 X -> Y，其决定因素 X 都必须是超键。[1] "
                            "而 3NF 相对宽松：如果 X 不是超键，只要依赖右侧的属性都是主属性（包含在候选键中），仍然满足 3NF。[2]"
                        ),
                        model="deepseek-chat",
                        citations=[
                            {"n": 1, **sources[0]},
                            {"n": 2, **sources[1]},
                        ],
                        context_sources=sources,
                    )

                if len(pub_chunks) >= 2:
                    c3 = pub_chunks[1]
                    s3 = {
                        "material_id": int(c3["material_id"]),
                        "chunk_id": int(c3["chunk_id"]),
                        "material_revision": int(c3["material_revision"]),
                    }
                    knowledge_repo.insert_qa_log(
                        conn,
                        enrollment_id=db_enrollment_id,
                        question="选课与资料写入时为什么要先锁定课程行？",
                        status="answered",
                        answer=(
                            "在 READ COMMITTED 隔离级别下，选课与资料写入前先对课程主行执行 SELECT ... FOR UPDATE，"
                            "可以串行化同一课程的并发容量扣减与状态变更，避免最后名额超卖及退课并发写入冲突。[1]"
                        ),
                        model="deepseek-chat",
                        citations=[{"n": 1, **s3}],
                        context_sources=[s3],
                    )

    # 7. Final counts summary
    counts: dict[str, int] = {}
    with database.connection() as conn, conn.cursor() as cursor:
        for table_name in (
            "users",
            "courses",
            "enrollments",
            "materials",
            "material_chunks",
            "qa_logs",
        ):
            cursor.execute(f"SELECT COUNT(*) AS total FROM {table_name}")
            counts[table_name] = int(cursor.fetchone()["total"])
    return counts


def seed_rich_data() -> dict[str, int]:
    settings = get_settings()
    database = Database(settings.seekdb_path, settings.seekdb_database)
    database.open()
    try:
        apply_migrations(database, settings.seekdb_database)
        return seed_into_database(database)
    finally:
        database.close()


def main() -> None:
    counts = seed_rich_data()
    print("SeekCourse rich dataset seeded:", json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()

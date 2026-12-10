# SeekCourse

基于 SeekDB 的智能课程管理与学习知识库系统。完整需求、接口、函数签名和验收标准见 [PROJECT_SPEC.md](PROJECT_SPEC.md)。

## 环境

- Python 3.12+（已在 Python 3.13 + `pylibseekdb` 1.4.1 上验证）
- 目标部署环境为 WSL2 / Ubuntu 24.04；`pylibseekdb` 同时提供 Linux、macOS 和 Windows 包
- SeekDB 以嵌入式方式运行，数据目录由 `SEEKDB_PATH` 指定，建议使用纯 ASCII 路径

## 本地启动

```bash
python3.12 -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e '.[dev]'          # 或 pip install -r requirements.txt
cp .env.example .env
# 修改 .env 中的 JWT_SECRET 和 TEACHER_INVITE_CODE
python -m scripts.init_db
python -m scripts.seed_demo      # 可选：导入演示账号和课程
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

- 应用：`http://127.0.0.1:8000/`
- OpenAPI：`http://127.0.0.1:8000/docs`
- 就绪检查：`GET /api/v1/health/ready`，数据库不可用或迁移版本不匹配时返回 `503`

`python -m scripts.init_db` 可重复执行，只应用缺失的迁移，不会清空已有数据库。`python -m scripts.seed_demo` 可重复执行，跳过已存在的账号、课程和选课记录。

演示账号：

| 角色 | 用户名 | 密码 |
| --- | --- | --- |
| 教师 | `demo_teacher` | `demo-password` |
| 学生 | `demo_student` | `demo-password` |

## 已实现范围

- `app/core/`：SeekDB 嵌入式连接、READ COMMITTED 写事务、一致性读快照、数据库错误映射、JWT/Argon2id 认证、统一错误格式、请求 ID 与日志
- `migrations/001_core.sql`：`users`、`courses`、`enrollments` 及索引、约束
- 认证：注册（教师邀请码）、登录、本人资料查询与修改、登录限流
- 课程：教师建课/改课/删课，登录用户分页浏览、按标题和教师查询、课程详情、教师统计
- 选课：学生选课/退课、本人选课列表、单课选课状态；容量与人数在同一事务内更新
- 页面：`/` 登录注册、`/courses` 课程目录、`/my-courses` 已选课程、`/courses/{id}` 课程详情与统计

资料、笔记、向量检索和课程问答由 `002_knowledge.sql` 及对应模块实现。核心 JOIN、统计、事务分步和授权向量查询见 [queries.sql](queries.sql)。

## 前端资源

页面位于 `app/web/pages/`，脚本与样式位于 `app/web/static/`。运行时直接使用已生成的 `app/web/static/app.css`，不需要 Node。

修改页面或脚本后重新生成 Tailwind 样式：

```bash
npm install
npm run build:css
```

## 测试

```bash
pytest
ruff check app scripts tests
```

测试使用真实的嵌入式 SeekDB，在仓库根目录下的 `.test-data/` 创建独立临时数据库，每个用例前清空业务表；并发选课用例使用不同连接验证容量控制。

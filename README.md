# SeekCourse

基于 SeekDB 的智能课程管理与学习知识库系统。完整需求、接口、函数签名和验收标准见 [PROJECT_SPEC.md](PROJECT_SPEC.md)。

## 本地启动

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
# 修改 .env 中的 JWT_SECRET 和 TEACHER_INVITE_CODE
uvicorn app.main:app --reload
```

当前提交提供应用、配置、认证边界、健康检查和测试骨架。SeekDB 驱动及迁移按开发规范中的“开工验证”结果接入。

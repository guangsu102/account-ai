# Alembic 数据库迁移

## 快速开始

### 首次初始化（干净数据库）

```bash
# 1. 安装依赖
pip install alembic>=1.13.0

# 2. 执行所有迁移（自动创建全部表）
alembic upgrade head

# 3. 写入平台种子数据
python -m master.scripts.init_db
```

### 开发阶段

```bash
# 生成新迁移（当 model 变更后）
alembic revision --autogenerate -m "描述变更内容"

# 应用新迁移
alembic upgrade head

# 回滚上一个迁移
alembic downgrade -1

# 查看当前版本
alembic current

# 查看迁移历史
alembic history
```

### 生产部署

```bash
# 检查迁移状态（不执行）
alembic stamp head

# 仅运行未应用的迁移
alembic upgrade head

# 回滚到指定版本
alembic downgrade <revision>
```

## 迁移文件命名规范

```
格式: YYYYMMDD_HHMMSS_<rev>_<slug>.py
示例: 20250101_000000_0001_initial_create_tables.py
      20250215_143022_0002_add_account_index.py
```

## 注意事项

- **不要手动编辑已提交到版本库的迁移文件**，每次 schema 变更都要生成新的迁移文件。
- `master/alembic/env.py` 会自动从 `master.core.config.settings` 读取数据库 URL，无需手动配置。
- 首次迁移 `0001` 包含所有表的创建，与 `init_database()` 的 `create_all()` 效果相同。
- `init_db.py` 的种子数据逻辑保持不变，迁移脚本只负责 schema 管理。

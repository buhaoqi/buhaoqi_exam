# 不好奇在线考试

面向河北省对口升学、中职单招和普高单招的在线备考与陪考系统。当前仓库包含 Django REST Framework 后端，提供考试目录、题库管理和管理员题目 API。

## 后端开发环境

要求 Python 3.11 或更高版本。命令在 `backend/` 目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

编辑 `.env` 填入本地 MySQL 连接参数，并先创建对应数据库。然后运行：

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

管理后台地址为 `/admin/`，管理员题目 API 位于 `/api/questions/`。题目列表支持分页和科目、章节、题型、难度、状态筛选；POST 新增题目，`/api/questions/<id>/` 查看详情。

## 测试

测试使用项目配置的 MySQL 数据库（Django 会创建测试数据库），执行：

```bash
python manage.py test
```

新增题目 API 回归测试覆盖管理员权限、严格字段校验、题型选项规则、知识点科目归属、导入编号重复、事务完整性和详情响应结构。

## 当前项目边界

当前代码尚未实现学生注册/登录 API、练习和答题记录、错题/掌握度、会员支付、AI 学情总结及前端。规划与开发顺序以产品需求确认后的阶段清单为准。

## 配置与数据安全

真实配置放在 `backend/.env`，不得提交。`.env.example` 只包含变量名和示例值。SQLite 数据库、虚拟环境、缓存及本地导入数据均不纳入版本控制。生产环境必须使用独立密钥、关闭 DEBUG 并配置受限的 ALLOWED_HOSTS。

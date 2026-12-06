# 不好奇在线考试

面向河北省对口升学、中职单招和普高单招的在线备考与陪考系统。后端使用 Django、Django REST Framework 和 MySQL，提供学生练习、学习记录与管理员题库管理 API。

## 本地启动与数据库迁移

要求 Python 3.11 或更高版本。以下命令在 `backend/` 目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

在 `.env` 中填写 MySQL 数据库名、用户名、密码、主机和端口，并先创建数据库。随后执行：

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

新增模型或字段后，先运行 `python manage.py makemigrations`，再运行 `python manage.py migrate`。已有迁移已包含认证令牌、答题记录和个人收藏表。管理后台地址为 `/admin/`。

## 认证

学生注册或登录成功后会得到 token。除注册和登录外，学生 API 需要在请求头携带：

```http
Authorization: Token <token>
```

管理员题库 API 还要求该账号具有 Django 管理员权限。退出会删除当前 token。

注册示例：

```bash
curl -X POST http://127.0.0.1:8000/api/accounts/register/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"student01","password":"A-strong-password-928!","nickname":"小明"}'
```

登录示例：

```bash
curl -X POST http://127.0.0.1:8000/api/accounts/login/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"student01","password":"A-strong-password-928!"}'
```

成功响应包含 `token` 和 `user`。注册密码会执行 Django 配置的密码强度校验；重复用户名、弱密码或登录凭据错误返回 400。

## API 清单

所有路径以 `http://127.0.0.1:8000` 为例。JSON 请求使用 `Content-Type: application/json`。

| 方法 | 路径 | 权限 | 用途 |
|---|---|---|---|
| POST | `/api/accounts/register/` | 公开 | 注册并签发 token |
| POST | `/api/accounts/login/` | 公开 | 登录并取得 token |
| POST | `/api/accounts/logout/` | 登录学生 | 注销当前 token |
| GET | `/api/catalog/` | 登录学生 | 获取启用产品、已发布考季、科目、章节和知识点目录 |
| POST | `/api/catalog/exam-sessions/` | 登录学生 | 按已发布试卷配置开始模拟考试并固定抽题 |
| GET | `/api/catalog/exam-sessions/` | 登录学生 | 查看本人最近 50 场考试 |
| GET | `/api/catalog/exam-sessions/<id>/` | 登录学生 | 查看本人考试；交卷后显示正确答案和解析 |
| POST | `/api/catalog/exam-sessions/<id>/answers/` | 登录学生 | 保存本场一道题的答案 |
| POST | `/api/catalog/exam-sessions/<id>/submit/` | 登录学生 | 提交考试并查看计分结果 |
| GET | `/api/questions/practice/questions/` | 登录学生 | 浏览已发布题目，支持筛选 |
| GET | `/api/questions/practice/questions/<id>/` | 登录学生 | 查看练习题，不返回正确答案或解析 |
| POST | `/api/questions/answers/` | 登录学生 | 提交答案，服务端判分并记录 |
| GET | `/api/questions/answers/history/` | 登录学生 | 查看自己的答题记录 |
| GET | `/api/questions/mistakes/` | 登录学生 | 查看最近一次仍答错的题目 |
| GET | `/api/questions/knowledge-stats/` | 登录学生 | 查看个人知识点作答次数和正确率 |
| GET | `/api/questions/review-recommendations/` | 登录学生 | 查看薄弱知识点、待订正错题及建议练习题 |
| GET/POST | `/api/questions/bookmarks/` | 登录学生 | 查看收藏；POST 收藏已发布题目 |
| DELETE | `/api/questions/bookmarks/<id>/` | 登录学生 | 删除自己的收藏 |
| GET | `/api/questions/learning-overview/` | 登录学生 | 查看今日与累计学习概览 |
| GET | `/api/questions/` | 管理员 | 管理题目列表 |
| POST | `/api/questions/` | 管理员 | 新增草稿题目 |
| GET | `/api/questions/<id>/` | 管理员 | 查看题目详情（含答案和解析） |

学生题目筛选参数：

| 参数 | 含义 |
|---|---|
| `product` | 考试产品 ID |
| `year` | 考试年度 |
| `subject` | 科目 ID |
| `chapter` | 章节 ID |
| `knowledge_point` | 知识点 ID |
| `page` | 页码，默认 1 |
| `page_size` | 每页条数，默认 20，最多 100 |

示例：`GET /api/questions/practice/questions/?subject=2&chapter=5&page=1&page_size=20`。所有筛选 ID 和年度必须是正整数；无效值返回 400。未发布考季、停用考试产品/科目和非已发布题目不会出现在学生目录或练习列表中。

管理员题目列表额外支持 `question_type`（`single`、`multiple`、`judge`）、`difficulty`（1、2、3）和 `status`（`draft`、`published`、`archived`）筛选。

答题示例：

```bash
curl -X POST http://127.0.0.1:8000/api/questions/answers/ \
  -H 'Authorization: Token <token>' -H 'Content-Type: application/json' \
  -d '{"question":12,"selected_labels":["A"],"elapsed_seconds":18}'
```

服务端只接受已发布题目，正确答案和学生身份均由服务端确定。响应包含 `is_correct`、`correct_labels` 和 `analysis`。

开始模拟考试请求：`{"paper": 3}`。考试时系统按试卷各题型配置随机抽题，并固定题目、顺序和分值。考试过程中，答案请求示例为 `{"question": 12, "selected_labels": ["A"]}`。交卷后服务端评分；单选、判断和多选题均为完全答对才得该题分值，否则 0 分。未作答得 0 分。考试超时会自动交卷；超时后的答案修改返回 409。交卷后不能继续修改答案，重复交卷会返回已有结果。考试历史、详情和答案写入均限定在当前登录学生名下。

## 分页和错误格式

分页列表返回 `{ "count": ..., "next": ..., "previous": ..., "results": [...] }`。知识点统计、目录和学习概览是汇总响应，不分页。

常见状态码：`200` 成功读取/登录，`201` 创建或提交成功，`204` 注销/删除成功，`400` 输入或业务规则错误，`401` 未认证/令牌无效，`403` 已登录但权限不足，`404` 资源不存在，`409` 数据库唯一约束冲突。

字段错误示例：

```json
{"selected_labels": ["该题只能选择一个选项。"]}
```

通用认证错误示例：

```json
{"detail": "Authentication credentials were not provided."}
```

响应文本会随字段和具体规则变化；客户端应优先按状态码及 JSON 字段处理，不要依赖完整错误句子做逻辑判断。

## 测试

测试使用独立的内存 SQLite 配置，不连接或改动开发 MySQL 数据库：

```bash
DJANGO_SETTINGS_MODULE=config.test_settings python manage.py test accounts catalog questions
```

测试覆盖账号、题库规则、事务回滚、学生答题、错题、目录、复习建议、收藏和学习概览。MySQL 测试需要数据库账号有创建测试数据库的权限；未配置时使用上述 SQLite 命令。

## 配置说明

真实配置保存在 `backend/.env`，不得提交；`.env.example` 仅提供变量名示例。SQLite 数据库、虚拟环境和缓存文件已加入忽略规则。当前设置仅用于开发；部署前需单独配置安全密钥、关闭 DEBUG、限制 ALLOWED_HOSTS 并轮换测试凭据。

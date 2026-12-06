
# 导入 DRF 的分页工具
from rest_framework.pagination import PageNumberPagination

# 定义题目列表分页类
class QuestionPagination(PageNumberPagination):

    # 默认每页显示 20 条数据
    page_size = 20

    # 允许前端通过 page_size 参数修改每页数量
    page_size_query_param = "page_size"

    # 限制每页最多显示 100 条数据
    max_page_size = 100

"""业务路由汇总：通用资源路由 + 出航天气核验专用路由。"""
from app.routers import departure, resource

# 专用路由包含 /api/departure/... 等固定路径，先注册以避免被 /api/{module}/{entry_id} 抢先匹配。
ROUTERS = [departure, resource]

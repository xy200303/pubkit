# pubkit（Python MCP + CLI 服务包）

标准 `src/` 布局的多平台内容编译与自动分发包，统一封装 **微信公众号**、**CSDN**、**知乎专栏** 的图床隔离上传、排版适配、草稿同步与发布。

## 目录结构

```text
pubkit/
  pyproject.toml          # PEP 621 标准包定义
  pubkit / pubkit.cmd     # 跨平台免安装直调启动器（自动注入 src 与 .venv）
  src/pubkit/
    __main__.py           # stdio MCP 与 CLI 统一入口
    server.py             # MCP 工具注册
    env.py                # 无状态多账号配置加载（accounts/<id>.env）
    bp.py                 # 跨平台 BrowserPilot 客户端
    adapt.py              # 一源三端排版转换器（委托 @wenyan-md/cli 与 @wenyan-md/core）
    cache.py              # 按账号 + 平台双重隔离的图床哈希缓存
    visual.py / chart.py  # 一手原图截取（page_capture）、@2x 矢量框图（diagram_render）、出版级数据图（chart_render）
    image.py / render.py  # AI 封面生图、比例裁切与 wenyan 公众号渲染桥接
    platforms/            # wechat.py / csdn.py / zhihu.py
  tests/
    test_pubkit.py        # 单元测试
```

## 安装与运行

```bash
# 可编辑安装（可选，不安装也可直接用 ./pubkit/pubkit 或 pubkit\pubkit.cmd 运行）
pip install -e ./pubkit

# 运行单元测试
python -m unittest discover -s pubkit/tests -v

# 查看全部工具与状态
./pubkit/pubkit tools
./pubkit/pubkit status
```

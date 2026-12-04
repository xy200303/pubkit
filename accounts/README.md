# 多账号配置目录（`accounts/`）

一套运营矩阵对应一份独立的 `<account_id>.env` 文件（仅 `_template.env` 与本说明入库，真实 `.env` 已被 `.gitignore` 忽略）。

## 使用方式

1. **新建账号配置**：
   ```bash
   cp accounts/_template.env accounts/geek_cloud.env
   cp accounts/_template.env accounts/ai_lab.env
   ```
2. **绑定独立 BrowserPilot 环境**：
   在 BrowserPilot 中为每套账号新建独立环境（如 `极客小云主号`、`AI实验室`），分别扫码登录各自对应的微信公众号、CSDN、知乎，并把环境名或 `env-xxx` ID 填入对应 `.env` 的 `BROWSERPILOT_ENV`。
3. **文章显式绑号**：
   每篇文章在 `articles/<slug>/meta.json` 中强制填写 `"account": "geek_cloud"`。同步或发布时无状态读取对应 `.env`、使用隔离的 `state/accounts/<account_id>/` 图床与 Token 缓存，并自动校验浏览器当前登录账号，杜绝跨号串发。

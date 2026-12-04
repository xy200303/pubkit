# 操作手册

只管工具怎么用。写法见 `WRITING.md`，红线见 `AGENTS.md`。

## 一条命令走完

```bash
python3 scripts/run_article.py articles/<slug>            # 渲染 + 建草稿 + 发预览二维码
python3 scripts/run_article.py articles/<slug> --publish  # 再加发表；卡验证会把二维码发飞书
python3 scripts/run_article.py articles/<slug> --render-only
```

它会依次做：图片转 mmbiz 直链 → wxmd 渲染 → 建/改草稿（同名自动改稿）→ 声明原创 → 发预览二维码 →（可选）发表，卡验证就发验证二维码。

二维码由建稿流程自己产出，不用另外取：

- `wx_create_draft` / `wx_edit_draft` 返回的 `artifacts.qr` 就是预览二维码路径
- 发表阶段的验证码用 `wx_qr(kind="verify")` 取
- 手工取：`python3 scripts/qr_tool.py preview|verify|auto --send`

## 文章目录

```
articles/<日期-slug>/
  meta.json    title / digest / theme / font / cover / sources / keywords
  body.md      正文，不含一级标题，图片写 images/xxx.png
  images/      配图
  render/      渲染产物
```

## 单独执行某一步

| 要什么 | 命令 |
| --- | --- |
| 只看渲染 | `python3 scripts/build_article.py articles/<slug>` |
| 补发预览二维码 | `python3 scripts/send_preview_qr.py` |
| 发验证二维码 | `python3 scripts/send_verify_qr.py` |
| 把全文发飞书 | `python3 scripts/feishu_send_md.py articles/<slug>/body.md --full` |

## 故障处理

| 现象 | 处理 |
| --- | --- |
| 建稿中途失败 | `wx_edit_draft` 重跑，或 `wx_create_draft` 带 `resume_from` |
| 正文粘贴失败 | 多半有弹层；粘贴前会先点「继续插入」 |
| 原创声明失败 | 弹窗里只填「作者」，别碰赞赏账户 |
| 预览链接失效 | 链接是一次性的，验证会消耗；改用二维码（`send_preview_qr.py`） |
| 卡微信验证 | 二维码用 `send_verify_qr.py` 发给用户扫 |
| 40164 | 出口 IP 不在白名单，加 `42.194.149.138` |
| 掉登录 | 让用户扫码，停 |

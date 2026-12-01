# PO Backport Desk：译文三方回移工作台

[English](README.md) · [操作实录](https://master-626.github.io/po-backport-desk/watch.html) · [下载发行版](https://github.com/Master-626/po-backport-desk/releases/tag/v0.1.0)

![真实的三方校样工作台](docs/media/cover.png)

开发版改进了译文，LTS 又有自己的术语。这个工作台让维护者决定**究竟哪一条能回移**，而不是将整份目录复制覆盖。用上次共同确认的 PO 作基线，本次上游 PO 作候选，当前 LTS PO 作目标。可另附 LTS POT 限定范围。原始文件不被修改，输出为新的 PO 与逐项审核报告。

## 运行实物

下载应用 wheel 与 SHA256SUMS，核对摘要后，在 Python 3.11+ 虚拟环境执行：

~~~sh
python -m pip install --no-index --no-deps ./po_backport_desk-0.1.0-py3-none-any.whl
po-backport -w local-desk demo
po-backport -w local-desk serve
~~~

浏览器打开 **http://127.0.0.1:8766**。先在法文码头样例中比较同一条目的三份内容，再筛出冲突。只有明确选择的可转移项才会写入；未选择表示保留 LTS。刷新页面仍可继续审核，导出必须使用新名称。

按**上下文＋单数源文＋复数源文**匹配；两个 “Open” 可以属于不同条目。fuzzy 或不完整译文不自动带回，源文改写也不当作同义。只有目标分支修改的内容保留；双方各自修改的冲突需要人工权衡。语言、复数规则或输入字节不符会拒绝继续，不用模糊匹配掩盖问题。

## 从自己的文件开始

~~~sh
po-backport -w lts-review init base.po upstream.po target.po --scope lts.pot
po-backport -w lts-review review --status conflict
po-backport -w lts-review serve
~~~

若只有 POT，没有既有 LTS 翻译，先 `po-backport seed lts.pot upstream.po new-fr.po` **新建空的对应语言 PO**；这不会还原不存在的旧译文。每个工作区对应一组快照，更换输入就新建工作区。不得复用另一组输入的审批。交接后用 `po-backport -w lts-review verify 导出名` 复核输出摘要。同名交付不覆盖；中断后可用 `recover` 清理遗留暂存并重试。

[示例](examples/quayside)中有 CRLF、上下文同名、两种复数、LTS 独有译文、冲突、fuzzy 和改写后的源文。运行 `python examples/verify_handoff.py`（先安装 `requirements-qa.lock`）可用 Babel 独立读取输出、编译 MO，再用 GNUTranslations 实际查询；还将整份交付与独立构造的预期字节比较。公开 Linux CI 另用 GNU msgfmt 验证。工具仅处理本地数据，不上传；工作目录含真实译文，不是加密保险库。MIT 许可，AI 协助开发，公开演示使用原创合成数据。

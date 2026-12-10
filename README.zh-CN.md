# PO Backport Desk：译文三方回移工作台

[English](README.md) · [操作实录](https://master-626.github.io/po-backport-desk/watch.html) · [下载发行版](https://github.com/Master-626/po-backport-desk/releases/tag/v0.1.0)

![真实的三方校样工作台](docs/media/cover.png)

开发版改进了译文，LTS 又有自己的术语。这个工作台让维护者决定**究竟哪一条能回移**，而不是将整份目录复制覆盖。用上次共同确认的 PO 作基线，本次上游 PO 作候选，当前 LTS PO 作目标。可另附 LTS POT 限定范围。原始文件不被修改，输出为新的 PO 与逐项审核报告。

需要 **Python 3.11+**，运行时仅使用标准库。支持本地浏览器工作台与 CLI；每个工作区保存一组输入快照及其明确选择。支持 UTF-8 单域 PO/POT，单个输入最大 4 MiB。浏览器服务只监听 `127.0.0.1`，也可直接使用 CLI。

## 运行实物

下载应用 wheel 与 SHA256SUMS，核对摘要后，在 Python 3.11+ 虚拟环境执行：

~~~sh
python -m pip install --no-index --no-deps ./po_backport_desk-0.1.0-py3-none-any.whl
po-backport -w local-desk demo
po-backport -w local-desk serve
~~~

浏览器打开 **http://127.0.0.1:8766**。先在法文码头样例中比较同一条目的三份内容，再筛出冲突。只有明确选择的可转移项才会写入；未选择表示保留 LTS。刷新页面仍可继续审核，导出必须使用新名称。

按**上下文＋单数源文＋复数源文**匹配；两个 “Open” 可以属于不同条目。fuzzy 或不完整译文不自动带回，源文改写也不当作同义。只有目标分支修改的内容保留；双方各自修改的冲突需要人工权衡。语言、复数规则或输入字节不符会拒绝继续，不用模糊匹配掩盖问题。

复数条目按所有形式一起决定：即使上游只改了单数形式、LTS 只改了另一形式，也仍是冲突。明确选择上游会采用它的全部形式；未选择或选择 `skip` 都保留 LTS。未修改的目标字节保持原样，被选中的译文字符串可能重新转义或换行。

## 从自己的文件开始

~~~sh
po-backport -w lts-review init base.po upstream.po target.po --scope lts.pot
po-backport -w lts-review review --status conflict
po-backport -w lts-review serve
~~~

继续未完成的审核时，可使用：

~~~sh
po-backport -w lts-review review --undecided
po-backport -w lts-review review --undecided --status conflict
po-backport -w lts-review review --undecided --status candidate --query "file-menu"
~~~

`--undecided` 隐藏已明确选择 `skip` 或 `take_upstream` 的条目，只筛选返回的 `entries`，不保存或更改选择。`counts` 仍是整次审核的统计，审核 ID、`choices` 与 `exports` 的含义不变。文本筛选不区分大小写，搜索上下文和单数源文。去掉该选项即可重新看到已决定的条目。所有 `po-backport` 命令也可写成 `python -m po_backport_desk`。

若只有 POT，没有既有 LTS 翻译，先 `po-backport seed lts.pot upstream.po new-fr.po` **新建空的对应语言 PO**；这不会还原不存在的旧译文。每个工作区对应一组快照，更换输入就新建工作区。不得复用另一组输入的审批。交接后用 `po-backport -w lts-review verify 导出名` 复核输出摘要。同名交付不覆盖；中断后可用 `recover` 清理遗留暂存并重试。

## 从源码安装与验证

在仓库根目录创建并激活虚拟环境后执行（源代码 ZIP 也适用）：

~~~sh
python -m pip install --require-hashes -r requirements-build.lock -r requirements-qa.lock
python -m pip install --no-build-isolation --no-deps -e .
python -m pip install ruff==0.14.10 pytest==9.0.2
ruff check .
python -m pytest
python -m unittest discover -s tests
python examples/verify_handoff.py
~~~

测试使用 `unittest.TestCase`，依赖准备完成后可离线运行。原有 `ci.yml` 保持 wheel 安装测试、Windows 覆盖、GNU gettext 与 Chromium 验证；独立的 `quality.yml` 在 push 与 pull_request 时使用 Ubuntu/Python 3.11、3.13 运行 Ruff 和 pytest。Ruff、pytest、Babel 均非运行时依赖。

仅运行测试时，无需安装应用包：准备好 Ruff 和 **pytest 8.0 或以上版本**后，可在干净的源码目录直接运行 `ruff check .`、`pytest` 和 `python -m unittest discover -s tests`，无需手动设置 `PYTHONPATH`。测试辅助模块会为 unittest 和子进程准备源码导入路径；已安装 wheel 的 unittest 验证会让子进程继续使用同一个 wheel。独立的交付验证脚本仍需安装应用与 Babel。轻量 CI 也直接验证无需环境变量覆盖的运行方式。

[示例](examples/quayside)中有 CRLF、上下文同名、两种复数、LTS 独有译文、冲突、fuzzy 和改写后的源文。运行 `python examples/verify_handoff.py`（先安装 `requirements-qa.lock`）可用 Babel 独立读取输出、编译 MO，再用 GNUTranslations 实际查询；还将整份交付与独立构造的预期字节比较。公开 Linux CI 另用 GNU msgfmt 验证。工具仅处理本地数据，不上传；工作目录含真实译文，不是加密保险库。MIT 许可，AI 协助开发，公开演示使用原创合成数据。

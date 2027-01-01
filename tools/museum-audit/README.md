# Archive audit toolbox / 博物馆候选预审工具

这是独立的资料预审工具，不是自动抓取器、馆藏发布程序或新内容提交。它不会改变网站目录、仓库内容、PR、视频、音轨。仅用于已授权的本地元数据和可信本地媒体。

## 架构

1. **输入快照**：本地 CSV、Git tree/PR 文件清单、PR 摘要或 Markdown 证据。输入是明确保存的时间点快照，不代表当前实时库；原始证据、私人候选、个人路径和日志均保留在仓库以外。
2. **索引 / sourcecheck.py**：归一化别名、按平台提取媒体 ID（保留大小写、分 P）、区分 Git blob SHA-1 与原始 SHA-1 / SHA-256。Internet Archive 同一集合不等于同一文件；上下文链接只提示关联。
3. **候选门槛**：来源、失传事实、准确版本的权利、原声或无声原证分开记录。即使字段齐全且未命中，也只进入人工验证。仍有官方原作、只因难搜而称失传、泛科普、权利不明的素材不得自动入馆。以本馆 README 的真实收录标准为准。
4. **本地技术检查 / media_probe.py**：可选信任的已安装 ffprobe，仅检查已获准本地视频容器中的视频和音频流。无音轨不等于原版就是无声；有音轨不等于可听、真实原声或已授权。不能将探测错误当作无音轨。不会补乐、转码、下载或重建声音。
5. **人工验收**：核对历史首发、原版与转载、版本完整性、画质、忠实原音和准确许可，排除馆藏/上游及已存在贡献分支的重复。入馆、媒体上传或PR必须另行授权，本工具没有写 Git、创建 PR 或上传的能力。

## 本地运行

Python 3.9+，元数据工具只依赖标准库。以下示例全部为合成测试数据，`example.invalid` 不是可访问的视频来源。

```console
cd tools/museum-audit
python sourcecheck.py --config examples/config.json --candidates examples/candidates.json --output example-report.json
python -m unittest -v test_sourcecheck test_media_probe
```

报告只能新建，不能覆盖旧报告。示例应给出同题/同源的人工复核提示、一个无元数据命中但权利未证的暂存项；两项均不能自动提交。默认不访问网络。可选 `--probe-youtube` 仅在适当情况下使用公开固定 oEmbed 元数据端点，不跟重定向、不取缩略图/影音；返回信息或失败都不能证明原版播放、作品下架或许可。

技术检查（需自行已有可信 ffprobe）：

```console
python media_probe.py /path/to/authorized-local-video.mp4
```

Windows 可用 `--ffprobe` 指定已安装可信程序路径；不要把私有视频、真实本机路径或探测报告放入任何公开 Git 提交。仅支持常规本地视频容器，拒绝网络 URL / 播放列表。命令对可信本地文件读取头信息，不验证播放可用性或内容完整性，更不能证明版权。媒体文件本身不随工具分发。

## 状态与证据

- 真实私下元数据审核的 v1.2 原工具曾读取 1,979 条快照索引、20/20 单测与一组真实回归。这一历史结果不是实时馆藏数量，也不提供真实候选清单。本公开准备版保留通用 sourcecheck，并用合成测试替换真实回归附件。
- 当前独立准备版运行 25/25 合成/单元测试；实际使用已有 ffmpeg/ffprobe 生成无音乐的短合成视频，分别验证无音轨与含静音音轨可区分。未读取或分发真实馆藏视频，未做感知指纹/内容音频识别，未发布任何候选。
- 更多待办参见 [ROADMAP.md](ROADMAP.md)。原项目网站和贡献分支不受此独立工具影响。

## 仓库题材门槛（离线元数据）

不能把“音轨/版权等字段齐全”当作“属于本馆”。预审现在单独输出 `museum_fit`。它不按标题或机构名称投票；普通航天科普不会因为画面罕见而自动通过，真正形成过网络梗的科技影像也不应被关键词一刀切。

- 候选的 `museum_fit.meme_status`：`documented`（已有网络传播/成梗记录）、`unrelated`（已判无关）或未知；把对应出处列入 `meme_evidence_urls`。
- `museum_fit.creator_original`：`documented_unavailable`（有原版确实不可得的历史佐证）、`available_from_creator`（原作者的原版仍在）或未知；把针对原版的证据列入 `creator_evidence_urls`。一条转载、孤立的 404/403、这批未命中、或原版一时找不到，均不能标成“已证不可得”。
- 输入为人的标注；工具仅验证声明与所需引用存在，不打开链接、不认证证词、不自动判断“失传”、法律或收录资格。来源和音轨真实性、精确授权、馆主决定仍独立。无声流或没有音轨不等于原版无声，更不授权补声。
- 旧格式无 `museum_fit` 仍能跑查重，但保持私下待补，不会被误报成可交人工验收。被拒或待补有稳定原因码，原始媒体从未打开。

离线复跑：`python sourcecheck.py --config examples/config.json --candidates examples/fit-candidates.json --output fit-report.json`（新建不可覆盖）；`python -m unittest discover -v`。合成例：无关科普、原版还在的旧梗都暂存；只有资料声明齐全且无重复提示的例子进人工核验，不允许上传。

### 归档快照：没有查到 ≠ 今日全库不重复

`config.as_of` 指本批比较的快照日期（YYYY-MM-DD）。可在每个输入旁加 `coverage`：`scope`、`complete`、`captured_on`、`indexed_rows`。须有同日的馆藏快照（`catalog`，CSV 或 Git 树）和贡献文件快照（`contribution_files`，PR 文件清单或完整分支树）；每项必须明确声明分页/批次完整且索引行数吻合。空的贡献清单必须明确声明为零，并不能用“没提供清单”代替。Git 树如截断或未知就暂存。仅 PR 标题、Markdown、旧目录、分支标签不能替代贡献文件清单。参见 examples/config.json。

缺字段、不同日或不完整仍报告在这批记录里发现的重复线索，但不把“未命中”当作“完整查重通过”。`snapshot.coverage_reasons` 给逐项原因。`claims_for_declared_date_only` 是用户提供的同日快照和声明的一致性检查，不是核实远端现状、所有分支、授权、许可或真实可得性；审核日不同须先更新来源，不因历史报告自动放行。补充资料可参与查重，但不能单凭一页备注宣称覆盖全库。

### 同批候选互查

`duplicate_triage` 针对旧快照；`batch_identity_groups` 针对这一批新候选。两条不同编号的候选若直接指向同一平台视频及分P，或同种算法指纹相同，就把两者都留在私下核对版本。不会自动合并或淘汰。每组只存一次候选清单，各候选仅引用组号；不在分组里重复输出原 URL/指纹。标题一样、同属一个合集、共同引用说明链接、或两个互相重叠但未完全相同的组，都不证明为同一原片。不检测平台间转码、片段相似或“听起来一样”。

### 输入格式自检（避免证据表的导出格式误导审核）

顶层 JSON 必须是候选数组，每行必须有不重复的整数/字符串 ID 及非空标题。无法辨认行身份时整批停止，不留下看似正常的报告。URL 与别名字段必须是数组，哈希字段必须是算法→指纹的对象，声明状态必须为字符串。其他结构错误会在 `input_errors` 列出字段与原因，单行保持私下待补，不阻断能辨认的其他候选；保留该行格式正确的媒体 ID/指纹以免漏报碰撞。不会把对象的键、数字或 null 当作证据，也不会把一个混杂非法值的列表视作完整证据。报告增加 `next_gate_counts` 供分流工作量统计。`input_errors=[]` 仅说明声明格式合法，并不保证引用的内容真实、有效或已获授权。

### Review CI / 发布前门槛

独立审阅分支 `dot/museum-audit-review-20270102` 的工具/其工作流发生变更时运行离线 CI。不触发馆藏网站发布，不上传产物，不读取私有文件、真实候选或音轨。checkout 固定官方提交且限定工具路径、单提交深度与 blob:none；检验实际工作区范围和 pack 体积后执行测试。测试数至少 80 项且不允许跳过，再执行真实 CLI 验证合成样例拒绝/转人工状态与零发布权限、零外联探测。这个门槛只验证代码回归，不能代替实际史料/权利审核。

本地打包前在 `tools/museum-audit` 执行 `python ci_gate.py`；CI 自动加 `--verify-ci-checkout`。通过后只可准备源码审阅包；README、合成 fixtures、测试和源码可以打包，真实记录与音视频必须始终排除。没有正式 Release、标签、PR 或生产部署权限。


### 显式人工候选队列（2027-01-02）

```console
python sourcecheck.py --config examples/config.json --candidates examples/review-candidates.json --output NEW-review.json --review-queue
```

默认旧门/报告不变；新队列选择后拒绝与 `--probe-youtube` 同用，不访问媒体或网络。复用原题材门槛、快照覆盖、完整候选检查和同批查重。仅对声明分流，**没有自动收录/排除视频真实性、自动权利认证或内容发布**。不要根据 NASA、其他来源域、普通科普/猎奇关键词自动给作品判分。明确人的选材理由，证据不足就保留待研究；罕见科技片段即使当过网络梗也须遵守本馆收录标准与原版可得性门槛。

- 可选 `curation_packet`： schema=`museum-review-packet/1`；version_sha256 须为已有合法候选 hashes.sha256 同一小写64位摘要（这里只核声明的一致性，不读媒体或重算文件）；`selection={reason,rationale}` 中 reason 仅 documented_internet_meme_recovery / declared_outside_scope / uncertain，rationale 为具体人类选材依据，最长600字符，不应包含私人资料。无包、未知版号或摘要留待补，不发明。
- `claims` 分为 meme、creator、loss、provenance、rights、audio_origin、audio_rights。每类是证据对象列表：`{url,scope,candidate_version_sha256,locator}`。url 需已列在该角色原证据字段（选材/作者证据在 museum_fit 内；其它角色沿用原字段），必须为合规 URL 声明；locator 写明支持判断的段落/日期/页码/时点，最长300字符。scope：meme 用 meme_history；creator/loss 用 original_history；其它用 exact_candidate；context_only 只能做参考，不能替代直接证据。每个对象均须绑定候选摘要。可以为同一真实证据分别注明不同作用与定位；不能把泛科普来源本身当成版权/失传/原声证据。此为结构核验，不证实引用内容。
- `audio={version_sha256,probe,audibility,origin}`：同票候选摘要；probe 为 audio_stream_present / no_audio_stream_detected / probe_failed / not_examined / no_video_stream（读取获准文件时由既有标题探测记录，当前例全部合成）；audibility 为 audible / silent / unknown；origin 为 original / documented_original_silent / replacement / unknown。原声需要同版本音轨、人的可听性/来源及精确权利证据；记录原作无声仍需原证及实际静音观察；编码的静音轨可以存在，但有音轨不代表可听，更不代表真实原声。失败/无证不补声，不下载、不转码、不合成原声，替换音轨只留人工判断。
- 分类：declaration_conflict_review（格式/版本/音频/证据矛盾）、declared_outside_scope（明确人工不选）、exact_identity_review（精确身份提示）、evidence_needed（缺声明或原门未过）、related_or_lexical_hint_review（相关/词形线索）、human_evidence_review_only（声明足以给人复核、仍不可发布）。输出原检查字段、逐项补证或冲突原因码，以及弱标题提示，不输出版本证据中的定位文字/摘要或 URL 明细。任何冲突不会因一个有效引文混在无效值里被忽略。
- 同批 Unicode 归一化标题二元组 Jaccard>=0.72（至少6个共享二元组、长度>=9）仅用于提示人工比较；标题相近或相同不证明媒体相同，不自动合并、删除、接受或判盗用。最多1500候选、20000候选对、过密桶跳过并显式报告 bounded_incomplete；不是视频感知指纹，也不证明没漏近似媒体。原精确查重继续运行。
- 有效案例仅供人工核对，owner_decision 一律 not_inferred；用户须另行授权媒体访问/投稿。本机审核工具本身没有 PR、Release、上传或外网调用路径。
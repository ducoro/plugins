# Ducoro 插件市场

[Ducoro](https://ducoro.ai) 官方插件仓库。

[English](README.md) | **简体中文**

每个插件围绕 Ducoro 的 Space、展板（Board）、Connector 与 `ducoro-cli` 能力打包一份 **领域职能声明**（`PLUGIN.md`）、按需逐级读取的树状资料（操作手册、参考文档、脚本、展板）与可选的 **MCP 服务声明**（`.mcp.json`）。

## 现有插件

| 插件 | 领域职能 | 包含内容 |
| --- | --- | --- |
| [内容运营（Content Operations）](plugins/content-operations) | 覆盖 14 个平台的端到端内容运营闭环（选题、创作、分发、互动、复盘与展板） | `PLUGIN.md` + 环节手册 + 14 平台包 + 脚本 + 展板 |
| [市场情报（Market Intel）](plugins/market-intel) | 持续追踪竞品、公司与赛道真实变化（客观快照 Diff、强溯源证据闸门与对比展板） | `PLUGIN.md` + 手册 + 公开源拉取器 + Diff/溯源脚本 + 展板 |
| [客户支持（Customer Support）](plugins/customer-support) | 持续处理多渠道用户反馈、P0/SLA 升级、根因飙升检测与防篡改回复护栏 | `PLUGIN.md` + 手册 + 多渠道导入 + 分诊/安全锁脚本 + 展板 |
| [经营财务（Business Finance）](plugins/business-finance) | 基于真实对账单与精确 `Decimal` 账本的经营对账、官方汇率、异常扣费与现金流跑道监控 | `PLUGIN.md` + 手册 + 账单解析器 + `Decimal` 核算/审计脚本 + 展板 |
| [软件工程（Software Stewardship）](plugins/software-stewardship) | 面向长期软件仓库维护：真实 Git 体检、实时 OSV 漏洞与许可证扫描、防漂移 SHA 审批锁、发布平台硬规则与静默监控展板 | `PLUGIN.md` + 手册 + Git/OSV/门禁/脉搏脚本 + 展板 |
| [法务合规（Legal Compliance）](plugins/legal-compliance) | 合同审阅、`.docx` 原生暗改比对、NDA 分诊、原文锚定与防底线泄漏审批锁、签约后自动续约与协议覆盖静默巡检 | `PLUGIN.md` + 手册 + OOXML 比对/门禁/台账脚本 + 展板 |
| [销售商机（Sales Pipeline）](plugins/sales-pipeline) | B2B 售前商机卫生体检、滑期缺口推演、零编造 `Decimal` 报价与 RFP Go/No-Go 门禁、防发错人与泄底牌外发锁、赢丢单比价复盘 | `PLUGIN.md` + 手册 + 商机/报价/外发护栏脚本 + 展板 |
| [产品设计（Product Design）](plugins/product-design) | W3C DTCG/CSS 设计系统 Token 漂移体检、WCAG 2.1 AA 精确对比度与标记审计、原文强溯源研究综合、防篡改研发交付与 UX 文案门禁、设计还原度 QA | `PLUGIN.md` + 手册 + Token/无障碍/研究/交付门禁脚本 + 展板 |
| [产品管理（Product Management）](plugins/product-management) | 精确 `Decimal` RICE/ICE 路线图与冲刺容量审计、DAG 依赖环与期限倒挂检测、10 项 PRD 防篡改锁、OKR 与指标记分卡、ADR 决策日志、反西瓜汇报门禁 | `PLUGIN.md` + 手册 + 路线图/需求锁/指标与决策脚本 + 展板 |
| [数据分析（Data & Analytics）](plugins/data-analytics) | 零依赖数据集完整度与主键体检、多方言只读 SQL 静态护栏、精确 A/B 与 Welch 检验及辛普森悖论检测、12 项精确对账与图表诚信交付锁 | `PLUGIN.md` + 手册 + 数据体检/SQL 护栏/统计/校验门禁脚本 + 展板 |

## 预设 Bot 角色

开箱即用的预设 Bot 将一个或多个领域职能插件与清晰的职责边界、推荐内置档位（`standard` / `plus` / `pro` / `max`）及四语人设（`en` / `zh` / `ja` / `ko`）打包成一键可招的团队成员：

| 预设角色 | 分类 | 挂载插件 | 推荐档位 |
| --- | --- | --- | --- |
| [产品与设计（Product & Design）](bots/product-design) | 产品与研发 | `product-management`、`product-design` | 进阶（`plus`） |
| [软件工程师（Software Engineer）](bots/software-engineer) | 产品与研发 | `software-stewardship` | 专业（`pro`） |
| [市场营销（Marketing）](bots/marketing) | 增长与市场 | `market-intel`、`content-operations` | 进阶（`plus`） |
| [销售顾问（Sales）](bots/sales) | 增长与市场 | `sales-pipeline`、`market-intel` | 进阶（`plus`） |
| [客户支持（Customer Support）](bots/customer-support) | 经营与合规 | `customer-support` | 标准（`standard`） |
| [数据分析师（Data Analyst）](bots/data-analyst) | 研究与数据 | `data-analytics` | 专业（`pro`） |
| [经营财务（Finance）](bots/finance) | 经营与合规 | `business-finance` | 专业（`pro`） |
| [法务合规（Legal）](bots/legal) | 经营与合规 | `legal-compliance` | 专业（`pro`） |

## 使用方式

- **Ducoro**：通过根目录 `marketplace.json` 自动同步本仓库，按需将插件挂载到不同 Bot，以领域职能（`<you><domain_roles>`）叠加生效。

凡是需要凭证的 MCP 服务声明均只写环境变量占位符（例如 `${EXAMPLE_MCP_TOKEN}`），真实密钥请在 Ducoro 本地凭证库中配置。

## 仓库结构

```text
marketplace.json                   # 插件市场索引
templates/
  starter-template/                # 新插件开发参考模板（不上架至插件市场）
plugins/
  <plugin-name>/
    LICENSE
    plugin.json                    # 插件清单
    PLUGIN.md                      # 一级领域职能与顶层目录地图（≤ 4,000 字符）
    .mcp.json                      # 可选：MCP 服务声明（严禁真实密钥）
    ...                            # 按需钻取的二三级操作手册、参考文档、脚本与展板
bots/
  <bot-id>/
    bot.json                       # 预设角色清单（avatarId、recommendedTier、plugins[]、四语名与简介）
    profiles/
      en.md                        # 四语人设正文（en / zh / ja / ko，≤ 1,000 字符）
      zh.md
      ja.md
      ko.md
```

## 参与贡献

- 人工贡献者请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
- AI Agent 请直接阅读 [AGENTS.md](AGENTS.md)，按清单新建、修改与校验插件。
- 安全问题请通过[私密漏洞报告](https://github.com/ducoro/plugins/security/advisories/new)反馈，详情见 [SECURITY.md](SECURITY.md)。

## 许可证

采用 [Apache License 2.0](LICENSE)。第三方服务及其文档适用各自的条款。

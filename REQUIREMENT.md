# 【S3-SALES-029】会员空间平台 · 报价审批流转接口：提交、同意、驳回、撤回与超时升级

- pid: 2404 / 类别 api / 难度 hard
- 参考价: 14500 分; 托管 funded
- 工单截止: 2026-12-14T15:59:59
- 平台链接: null

## 需求描述

【项目背景】客户是一家商务会员空间（约 100 家会员企业），正在从「场地运营方」升级为「产业资源连接平台」（下称「会员空间平台」）：会员数据中台与 CRM、知识库与 SOP 工作台、资源对接与商机流转、招商业务员工作台、微信小程序会员端、官网、管理驾驶舱，以及一组 AI 辅助工具。系统私有化部署在客户自有云账号，数据主权归客户。第一期共 30 周、6 个阶段，拆成 1500 个独立工单，本单是其中之一，由核心团队统一验收、集成。
【统一技术约定】后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis；工作台前端 React + TypeScript + TDesign；小程序为微信原生 + TypeScript + TDesign 小程序组件。业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数；配置与密钥只从环境变量读取；不得引入向境外发送数据的第三方 SDK；依赖其他工单的接口时，用接口桩或 mock 先行，并在 README 写明对接点。
【数据与保密】只用虚构的测试数据，不得使用任何真实个人信息或企业信息；交付物中不出现客户名称；本单信息仅用于完成本单。
【交付方式】代码：GitHub 仓库或 PR 链接（私有仓库请邀请审核），附 README（运行与测试方法）和测试结果；设计：Figma 链接或源文件；文档：Markdown、Word 或 PDF。
【所属阶段】Stage iii 业务框架与小程序 · 模块：业务员工作台 v1
【本单范围】实现审批单表 sales_quote_approvals（quote_id、revision、tier、status：pending / approved / rejected / withdrawn、submitted_by、submitted_at、snapshot_hash = calc_snapshot 的 SHA-256）与步骤表 sales_quote_approval_steps（approval_id、step_no、approver_id、approver_role、action：pending / approved / rejected / skipped、comment、acted_at、client_ip）。接口：POST /api/sales/quotes/{qid}/submit（调用审批路由服务；tier=rep 时直接置报价为 approved，并写一条 action=approved、comment=「顾问权限内」的记录；超出最大权限返回 422）；GET /api/sales/approvals?tab=todo|mine|done；POST /api/sales/approvals/{aid}/approve（意见可选）；POST /{aid}/reject（意见不少于 10 字）；POST /{aid}/withdraw（仅提交人，pending 时可撤回）。规则：只有当前步骤的审批人可操作，其他人返回 403；审批时防御性校验报价当前 calc_snapshot 哈希与 snapshot_hash 一致，不一致返回 409 QUOTE_CHANGED_SINCE_SUBMIT；全部步骤通过后报价置 approved、valid_until = 当前时间 + 15 天，并发出 quote.approved 事件（供房态预留与合同草稿订阅）；任一步驳回则报价置 rejected。超时：步骤待处理满 24 小时提醒审批人，满 48 小时同时通知会所负责人（通知接口用桩）。步骤记录只增不改。
【交付物】审批表模型与迁移、接口代码、超时提醒任务、接口测试、OpenAPI 描述、README
【依赖】S2-IAM（身份、角色与数据范围）（可先用接口桩或 mock）

## 验收标准

1. 非当前步骤审批人调用 approve 返回 403（测试用例）
2. 提交后报价快照被篡改，审批时返回 409 QUOTE_CHANGED_SINCE_SUBMIT（测试用例）
3. tier=site_manager 的报价需主管与会所负责人依次同意后才变为 approved（测试断言）
4. 驳回意见少于 10 字返回 422（测试用例）
5. 步骤待处理满 48 小时会通知会所负责人（冻结时间测试）

## 验收示例

[]

## 工具提示

{
  "source": "treg.to",
  "catalog": "https://treg.to",
  "mcp": "https://treg.to/mcp/",
  "needs": [
    {
      "need": "Company enrichment",
      "need_key": "j:companies.enrich",
      "status": "ok",
      "tools": [
        {
          "id": "companyenrich.companies.enrich.bulk.start",
          "provider": "CompanyEnrich",
          "capability": "companies.enrich.bulk.start",
          "platform": "companies",
          "kind": "data",
          "usd": 0.0588,
          "unit": "record",
          "ok_rate": 1
        },
        {
          "id": "companyenrich.companies.enrich.bulk.results",
          "provider": "CompanyEnrich",
          "capability": "companies.enrich.bulk.results",
          "platform": "companies",
          "kind": "utility",
          "usd": 0,
          "unit": "call",
          "ok_rate": 1
        }
      ]
    }
  ],
  "how_to_use": "Optional hints: these data tools are listed in the public treg.to catalog. Inspect one with `treg catalog get <id>` (treg CLI) or the treg MCP server https://treg.to/mcp/ using your own treg account; prices are treg's per-call USD prices and are paid by you. ClawHunt does not run, verify or endorse these tools; follow each platform's terms."
}
# 活动记录映射器（ClawHunt 3094）

会员空间平台 S2-IMP-023 的交付实现：把运营导出的「活动记录」表格映射为
`event` 与 `event_attendance` 两张表，自动识别场次级/参与人级两种形态，
解析中文时间写法，按手机号优先、姓名+企业兜底匹配会员，未匹配的按访客导入。

- 入口：`app/mapper.py` 的 `EventRecordMapper`
- 批次来源类型：`source_type=event_record`
- 运行前置：同组织下存在一份 `status=committed` 的会员名册批次（`member_roster_batch`）
- 技术栈：Python 3.11+、SQLAlchemy 2.x、PostgreSQL 16、pytest

## 目录

| 路径 | 作用 |
| --- | --- |
| `app/columns.py` | 列别名表、表头规范化、形态识别 |
| `app/enums.py` | 形态/状态/来源/问题码/严重级别枚举与别名表 |
| `app/timeparse.py` | 时间单元格解析（区间/中文口语/全天） |
| `app/dates.py` | 活动日期解析 |
| `app/text.py` | 全半角折叠、繁转简、标题/姓名/企业/手机规范化 |
| `app/mapper.py` | 导入主编排：识别、解析、匹配、合并、问题记录 |
| `app/models.py` | `contact` / `member_roster_batch` / `import_batch` / `import_issue` / `event` / `event_attendance` |
| `app/schema.py` | schema 名校验与幂等创建（不含任何删除操作） |
| `app/db.py` | 从环境变量建 Engine，可按 schema 固定 search_path |
| `app/demo.py` | 虚构联系人 + 已提交名册的种子数据 |
| `app/cli.py` | `python -m app.cli import --file ...` |
| `scripts/setup_test_schema.py` | 幂等创建测试 schema 与表（无删除子命令） |
| `scripts/run_import.py` | 在固定 schema 内跑一遍导入，打印统计与场次清单 |
| `scripts/run_evidence.py` | 重新生成 `docs/checks/` 下的测试与编译记录 |
| `migrations/` | Alembic 迁移；建表 DDL 的唯一来源 |
| `fixtures/event_record/` | 两形态虚构样例、联系人种子、预期答案 JSON |
| `tests/` | pytest：形态、时间、匹配、合并、幂等、预检、答案比对 |
| `tests/unit/` | 不连库的纯逻辑测试（形态/时间/文本/列别名/匹配/合并/人数/schema 名） |
| `docs/checks/` | 测试、导入、离线与编译的真实输出记录 |

## 快速开始

```powershell
python -m pip install -r requirements.txt
# 把 DATABASE_URL 设为平台库连接串（只放环境变量，口令按 URL 编码）
$env:MAPPER_TEST_SCHEMA = "import3094_verify"
python scripts/setup_test_schema.py --schema import3094_verify --create-only
python -m alembic upgrade head
python scripts/run_import.py --file fixtures/event_record/event_level.csv
python scripts/run_import.py --file fixtures/event_record/attendee_level.csv --repeat 2
python -m pytest -q
# 不连库的纯逻辑测试（不需要 DATABASE_URL）
python -m pytest tests -q -m "not db"
```

测试使用调用方预先提供的固定 schema（`MAPPER_TEST_SCHEMA`）。`setup_test_schema.py` 只做
`CREATE SCHEMA IF NOT EXISTS` 与建表，`run_evidence.py` 随后执行 `alembic upgrade head`
（连接固定 `search_path`），`conftest.py` 也先升级到 head 再跑用例。每个用例结束按
`Base.metadata.sorted_tables` 逆序 `DELETE FROM` 清行，不删表、不删 schema。
**schema 的删除由 DBA 手工执行，本工具不做破坏性操作。**

`run_import.py` 复用同一固定 schema：幂等建 schema/表、`DELETE` 清空业务表后落种子，
导入、统计并打印清单，结束时保留 schema 供检查；`--repeat N` 可观察重复导入。
生产环境把 `DATABASE_URL` 指向平台库，并让 `EventRecordMapper` 在业务事务里运行即可
（它只 `flush`，不 `commit`）。导入异常时 runner 先回滚业务事务，再在独立事务里写一条
`status=failed` 的批次（含 `error_message`），不会半提交。

## 一、形态识别

看表头规范化后的列名：

1. 命中「参与人姓名 / 参与人 / 姓名 / 参会人姓名」或「参与人手机 / 手机号 / 手机 / 联系电话 / 电话」→ `attendee_level`；
2. 否则命中「报名人数 / 报名数」或「签到人数 / 签到数 / 实到人数」→ `event_level`；
3. 两者都没有 → 按 `event_level` 导入，并记一条 `SHAPE_ASSUMED` 警告。

识别结果写入 `import_batch.shape`（`event_level` / `attendee_level`）。

## 二、列别名与字段对照

| 规范字段 | 接受的表头 | 落库 |
| --- | --- | --- |
| `title` | 活动名称、活动主题、主题、活动标题、名称 | `event.title` |
| `event_date` | 活动日期、日期、举办日期 | `event.event_date` |
| `time_text` | 时间、活动时间、时段、活动时段 | `event.starts_at` / `ends_at` / `all_day` |
| `start_time` / `end_time` | 开始时间、起始时间 / 结束时间、终止时间 | 同上，优先于 `time_text` |
| `event_type` | 活动类型、类型 | `event.event_type` |
| `format` | 形式、活动形式、举办形式 | `event.format` |
| `venue` | 地点、场地、活动地点、会议室 | `event.venue_text` |
| `host_type` | 主办方类型、主办方、主办类型 | `event.host_type` |
| `registered_count` | 报名人数、报名数、报名总人数 | `event.registered_count` |
| `attended_count` | 签到人数、签到数、实到人数 | `event.attended_count` |
| `attendee_name` | 参与人姓名、参与人、姓名、参会人姓名 | `event_attendance` 匹配或 `guest_name` |
| `attendee_company` | 参与人企业、企业、公司、单位 | 匹配键或 `guest_company` |
| `attendee_phone` | 参与人手机、参与人手机号、手机号、手机、联系电话、电话 | 匹配键 |
| `attendance_status` | 参与状态、状态、签到状态 | `event_attendance.status` |
| `remark` | 备注、说明 | 仅用于诊断，不落库 |

枚举映射：活动类型（沙龙/讲座/路演/闭门会/社交/培训/参访）、形式（线下/线上/线上线下/混合）、
主办方（空间自办/会员企业主办/合作方主办）。无法识别时记 `ENUM_UNKNOWN` 警告并写 `other`。

## 三、时间解析

| 写法 | 开始 | 结束 | all_day |
| --- | --- | --- | --- |
| `14:00-16:00` | 14:00 | 16:00 | false |
| `14：00～16：00` | 14:00 | 16:00 | false |
| `9:30~11:00` | 09:30 | 11:00 | false |
| `下午2点到4点` | 14:00 | 16:00 | false |
| `晚上7点到9点` | 19:00 | 21:00 | false |
| `上午9点-11点半` | 09:00 | 11:30 | false |
| `全天` | 09:00 | 18:00 | true |

规则：

- 全角冒号、波浪号、`至/到/~/～` 统一；中文数字（两点、十点、十一点半）可读；
- 只有开始时间（如 `14:00` 或 `9点`）时按 120 分钟补结束，记 `TIME_END_INFERRED` 警告；
- `下午/晚上/傍晚/晚` 前缀对结束时间同样生效：`_natural_window()` 在结束段缺前缀时
  继承开始段前缀（`下午2点到4点` → 14:00-16:00、`晚上7点到9点半` → 19:00-21:30、
  `上午9点-11点半` → 09:00-11:30）；
- `24:00`、结束不晚于开始、无法识别 → `TIME_RANGE_INVALID`，该行跳过；
- 「全天」与显式区间同时出现时以显式区间为准（`全天 14:00-16:00` → 14:00-16:00）；
- 时区固定 `Asia/Shanghai`，`starts_at/ends_at` 存带时区时间。

## 四、自然键与去重

`natural_key = 规范化标题 + 活动日期 + 开始时间(HH:MM)`，`event` 上唯一约束
`(org_id, natural_key)`。规范化标题做 NFKC 全半角折叠、繁转简、去空白与中英文标点、
casefold，因此「会员专属沙龙：AI 与产业升级」「會員專屬沙龍 AI 與產業升級」「会员专属沙龙 AI 与产业升级」
视为同一场；开始时间不同则是两场。重复导入走更新，不新增行。

## 五、参与人匹配

1. 手机号：去分隔符与 `+86`/`0086` 前缀，必须是 `1[3-9]` 开头的 11 位手机号，命中 `contact.phone_normalized` 即 `match_method=phone`；
2. 姓名+企业：`match_key = 规范化姓名|规范化企业`，企业去掉「有限公司/股份有限公司/有限责任公司」后缀，命中即 `name_company`；
3. 都未命中：按访客导入，`contact_id=NULL`，保留 `guest_name/guest_company`，`match_method=guest`，记 `ATTENDEE_UNMATCHED` 警告；**不创建联系人**。

访客合并键为 `g:规范化姓名|规范化企业`；同名但企业不同视为两位访客。

## 六、合并与状态

`event_attendance` 唯一键 `(event_id, person_key)`，`person_key` 为 `c:联系人ID` 或访客键。
同一场同一人的多行合并为一条，`merged_count` 记本批出现的行数，`merged_rows` 记本批被合并掉的重复行数
（重复导入已存在记录按更新处理，不计合并）。状态取优先级最高：
`已签到(3) > 已报名(2) > 缺席(1) > 取消(0)`；未知状态记 `STATUS_UNKNOWN` 并按「已报名」处理。

## 七、人数与明细

- `event_level`：报名/签到人数即表内声明值，原样写入；无参与明细，因此只做同一行两个声明数的内部一致性校验：签到大于报名记 `COUNT_MISMATCH`（行级）。
- `attendee_level`：**不取声明值**。报名人数 = 该场非取消状态行数（已签到+已报名+缺席，`cancelled` 不计），
  签到人数 = 已签到条数；计算结果写回 `event.registered_count/attended_count`。
  声明值与计算结果不一致时另记 `COUNT_MISMATCH`（批次级，`row_number` 为空），声明值只用于对比。
- 声明值不是整数（如「三十」）→ `COUNT_INVALID` 警告，落 `NULL`。

## 八、问题代码

| 代码 | 级别 | 触发 | 处理 |
| --- | --- | --- | --- |
| `SHAPE_ASSUMED` | warning | 表头既无参与人列也无计数列 | 按场次形态导入 |
| `ROSTER_BATCH_MISSING` | error | 无 committed 名册批次 | 整体拒绝，抛 `PreconditionError` |
| `REQUIRED_FIELD_MISSING` | error | 活动名称/日期为空、参与人姓名与手机皆空 | 该行跳过 |
| `DATE_INVALID` | error | 日期无法解析或不存在 | 该行跳过 |
| `TIME_RANGE_INVALID` | error | 时间缺失、24:00、结束不晚于开始 | 该行跳过 |
| `TIME_END_INFERRED` | warning | 只有开始时间 | 补 120 分钟 |
| `ENUM_UNKNOWN` | warning | 类型/形式/主办方不在枚举 | 写 `other` |
| `COUNT_INVALID` | warning | 人数不是整数 | 落 `NULL` |
| `STATUS_UNKNOWN` | warning | 参与状态无法识别 | 按「已报名」 |
| `ATTENDEE_UNMATCHED` | warning | 手机与姓名+企业都未命中 | 访客导入，不建联系人 |
| `COUNT_MISMATCH` | warning | 场次形态：签到>报名；参与人形态：声明人数≠去重明细 | 告警；参与人形态写回明细计算值，场次形态保留声明值 |

错误行不阻断整批：批次仍 `committed`，问题写入 `import_issue`，`error_count/warning_count` 汇总。

## 九、样例与预期答案

`fixtures/event_record/` 全部为虚构数据：

- `contacts.json`：24 位联系人（含企业、手机），导入前种子；
- `event_level.csv`：12 行 → 12 场；第 8 个数据行「论坛」触发 `ENUM_UNKNOWN`，第 11 个数据行 35/36 触发 `COUNT_MISMATCH`；
- `attendee_level.csv`：36 行 → 9 场 / 27 条明细；9 行重复行并入（`merged_rows=9`），4 行未匹配 → 3 个访客键
  （2 位自然人：邵岚跨两场 2 键，陈默同场 2 行合并 1 键），
  会员社交夜声明 4 人、非取消明细 3 人，触发 `COUNT_MISMATCH` 且落库 `registered_count=3`；
- `expected_event_level.json` / `expected_attendee_level.json`：逐场、逐人、逐问题的预期答案，
  `tests/test_expected.py` 直接比对。

## 十、验收对照

| 验收 | 实现 | 证据 |
| --- | --- | --- |
| AC1 两形态识别并写 `batch.shape` | `columns.detect_shape` + `mapper.run_rows` | `tests/test_shape.py`、`docs/checks/log-02`、`log-03` |
| AC2 ≥6 种时间写法 | `timeparse.parse_time_window` | `tests/test_timeparse.py`（参数化覆盖全部写法） |
| AC3 未匹配转访客且联系人行数不变 | `mapper._match_contact` / `_import_attendee` | `tests/test_attendee.py`、`log-03`（contacts=24） |
| AC4 同人同场合并并保留已签到 | `mapper._upsert_attendance` + 状态优先级 | `tests/test_merge.py`、`tests/test_expected.py` |

离线复核（不连库，`pytest -m "not db"` 共 92 passed / 41 deselected）：

| 验收 | 离线用例 | 条数 |
| --- | --- | --- |
| AC1 | `tests/unit/test_pure_shape.py` | 3 |
| AC2 | `tests/test_timeparse.py` 23 + `tests/unit/test_pure_timeparse.py` 16 | 39 |
| AC3 | `tests/unit/test_pure_match.py` | 5 |
| AC4 | `tests/unit/test_pure_merge.py` | 10 |

AC3/AC4 的真实落库行为另由库测试复核：先
`python scripts/setup_test_schema.py --schema <name> --create-only`，再
`pytest -m db`（需 `DATABASE_URL` 与 `MAPPER_TEST_SCHEMA`）。

## 十一、证据

`docs/checks/`（由 `scripts/run_evidence.py` 与 `scripts/run_import.py --log` 生成）：

- `log-01-pytest.txt`：`python -m pytest -q` 全量结果（133 passed：92 纯逻辑 + 41 库测试）；
- `log-06-offline.txt`：`python -m pytest tests -q -m "not db"` 离线结果（92 passed, 41 deselected）；
- `log-02-event-level.txt`：场次样例 12 行 → 12 场；
- `log-03-attendee-level.txt`：参与人样例 36 行 → 9 场 / 27 条，contacts=24；
- `log-04-repeat.txt`：同一文件导入两次，第二次 `events_created=0`、`attendance_created=0`、`merged_rows=0`；
- `log-05-compile.txt`：`compileall` 通过。
- `log-07-schema.txt`：固定 schema 的幂等创建；
- `log-08-alembic.txt`：`alembic upgrade head`。

库测试运行在调用方提供的固定 schema 中，结束后只用 `DELETE` 清行，schema 保留；
测试拒绝 `public`、`pg_*` 等系统/保留名。
纯逻辑测试不读 `DATABASE_URL`，在完全没有数据库的机器上也能跑。

## 十二、边界与取舍

- 输入为 UTF-8 CSV（容忍 BOM），Excel 请先另存为 CSV；单文件、单组织；
- 时区固定 `Asia/Shanghai`；跨国活动需要按场地时区扩展；
- 「全天」固定 09:00-18:00（按工单），不按场地营业时间推导；
- 场次级样例没有参与人明细，人数以声明值为准，不与明细对账；
- 访客身份仅由「姓名+企业」字符串确定，同名同企业视为同一访客；后续接入 CRM 时可用访客键回填 `contact_id`；
- 批次失败（异常）时 runner 回滚业务事务，再用独立事务写 `failed` 批次与 `error_message`；
  业务层调用方需自行决定 commit/rollback，mapper 只 `flush`。

## 许可

MIT，见 `LICENSE`。

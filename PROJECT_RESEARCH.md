# HackerRank Orchestrate December 2026 — Project Research & Repository Inspection

> **Repository Root:** `hackerrank-orchestrate-december26-main/` (nested inside the workspace folder `c:\Users\Sneha\Downloads\hackerrank-orchestrate-december26-main\hackerrank-orchestrate-december26-main`)  
> **Inspection Status:** Read-only audit complete. No original challenge files were modified or deleted, and no agent/evaluator code has been implemented yet.

---

## 1. Challenge Requirements

From [problem_statement.md](file:///C:/Users/Sneha/Downloads/hackerrank-orchestrate-december26-main/hackerrank-orchestrate-december26-main/problem_statement.md), [README.md](file:///C:/Users/Sneha/Downloads/hackerrank-orchestrate-december26-main/hackerrank-orchestrate-december26-main/README.md), [AGENTS.md](file:///C:/Users/Sneha/Downloads/hackerrank-orchestrate-december26-main/hackerrank-orchestrate-december26-main/AGENTS.md), and [SUBMISSION.md](file:///C:/Users/Sneha/Downloads/hackerrank-orchestrate-december26-main/hackerrank-orchestrate-december26-main/SUBMISSION.md):

- **Core Problem ("Are the Campaigns Working?"):** Build an AI agent that evaluates marketing campaign performance across **30 client campaigns** and recommends, for each of **500 scored requests**, which ad variants to fund, in which eligible scopes (market/audience/placement), and how much budget (USD) to allocate, while protecting a secondary guardrail metric and staying within all spend/capacity limits.
- **Multimodal & Experimental Reasoning:**
  - Inspect ad copy, CTA labels, images, carousels, and videos when creative details change the recommendation or when the request asks for creative edits/new creative briefs.
  - Analyze completed A/B comparisons (`ab_tests.sqlite`) to explain what changed, what was held fixed, how primary/secondary metrics moved, and whether confounding variables invalidate single-element attribution.
  - Propose controlled future A/B tests when evidence is pending, incomplete, or requested—explicitly checking test cost and settlement timing when prices/deadlines are provided.
  - Use peer/competitor creatives and deliveries (`ad_source = 'peer'`, `case_id IS NULL`) as benchmarks or inspiration only when goal, audience, and measurement window are comparable, without allocating client budget to peer ads or ineligible scopes.
- **Required Deliverables (for final submission):**
  1. **`output.csv`** (at repository root): 500 data rows (plus header), one per `case_id` in `dataset/marketing_requests.csv`, generated programmatically by running the solution (`python3 code/main.py`)—never hand-edited.
  2. **`code.zip`**: Packaged contents of `code/` containing:
     - Runnable agent, tools, prompts, configuration templates, dependency manifest/lockfile, and a solution `README.md` with exact reproduction commands.
     - Runnable evaluator (`code/evaluation/main.py`) and scored agent traces.
     - `evaluation/evaluation.md`: One verdict (`Evidence`, `Reasoning`, `Decision`) per scored `case_id`.
     - `evaluation/usage_report.md`: Model providers/names, call counts, input/output tokens, total & per-request token/cost averages for the final full-dataset run.
  3. **`chat_transcript.zip`**: Contains `log.txt` (append-only development log formatted per `AGENTS.md`) and `agent-trace.zip` (exported coding-agent sessions per `agent_trace_instructions.md`).

---

## 2. Complete Dataset Inventory

### 2.1 Top-Level & `code/` Files
| Path | Size (bytes) | Purpose |
| --- | ---: | --- |
| `AGENTS.md` | 4,116 | Coding-agent checks, `log.txt` transcript format, submission rules |
| `agent_trace_instructions.md` | 6,594 | Instructions to export sessions into `agent-trace.zip` |
| `problem_statement.md` | 10,610 | Official challenge contract and requirements |
| `README.md` | 8,083 | Quick start, dataset overview, output/evaluation/packaging guide |
| `SUBMISSION.md` | 5,641 | Packaging rules for `code.zip`, `output.csv`, `chat_transcript.zip` |
| `code/main.py` | 0 | Empty starter placeholder for the agent entry point |
| `code/evaluation/main.py` | 0 | Empty starter placeholder for the evaluator |
| `code/evaluation/evaluation.md` | 0 | Empty starter placeholder for per-case evaluation verdicts |
| `code/evaluation/usage_report.md` | 0 | Empty starter placeholder for token/cost report |

### 2.2 `dataset/` CSV & Documentation Files
| File | Rows | Role | Sample vs Evaluation |
| --- | ---: | --- | --- |
| `dataset/marketing_requests.csv` | 500 | Scored client budget/creative requests across all 30 campaigns | **Evaluation Input** (0 overlap with sample `case_id`s) |
| `dataset/sample_marketing_requests.csv` | 37 | Worked sample requests across all 30 campaigns | **Sample / Dev Input** |
| `dataset/sample_output.csv` | 37 | Reference worked plans matched 1-to-1 by `case_id` to `sample_marketing_requests.csv` | **Sample / Ground-Truth Reference** |
| `dataset/output.csv` | 0 (header only) | Blank submission header template | **Schema Template** |
| `dataset/output_json.md` | — | Official JSON field guide and examples | **Spec Documentation** |

#### Request CSV Columns (`marketing_requests.csv` & `sample_marketing_requests.csv` — 13 columns)
1. `case_id` (unique identifier; 500 in scored, 37 in sample, disjoint sets)
2. `campaign_id` (`campaign_01` through `campaign_30`)
3. `question` (natural-language request, account notes, special rules, pricing/test terms, qualifying outcome prose)
4. `as_of` (`YYYY-MM-DD` evidence cutoff date)
5. `decision_deadline` (`YYYY-MM-DD` deadline by which booking/results must be usable)
6. `budget_usd` (remaining request budget in USD; all 500 scored requests have `budget_usd > 0`, whereas 1 sample case `case_34` has `budget_usd = 0`)
7. `objective` (`cost_per_outcome`: 418 scored / 34 sample; `net_value`: 52 scored / 2 sample; `max_confirmed_outcomes`: 30 scored / 1 sample)
8. `success_event` (exact event name matching `outcome_reports.event`)
9. `outcome_value_usd` (populated for 36 of 52 scored `net_value` rows and 2 of 2 sample `net_value` rows; empty on the other 16 scored `net_value` rows where per-ad/signed contribution terms are embedded in `question`)
10. `incentive_cost_usd` (populated on 10 scored rows, 0 sample rows; per-order incentive deducted in `net_value` calculations)
11. `secondary_metric` (exact metric name matching `secondary_reports.metric`; 33 distinct metrics in scored)
12. `secondary_operator` (`<=` in 490 scored rows; `>=` in 10 scored rows)
13. `secondary_limit_pct` (numeric threshold in percent, e.g., `6`, `8`, `10`, `92`)

### 2.3 `dataset/campaign_briefs/` (30 Markdown Files)
One `.md` brief per campaign (`campaign_01` through `campaign_30`). Each brief has a consistent 4-section structure:
- Header (`# Brand · Campaign Title`) and `- **Campaign ID** \`campaign_XX\``
- `## What the campaign is about` (product/offer, target geography, audience)
- `## Success criteria` (`Primary metric`, `Qualifying outcome` definition and attribution window)
- `## Budget` (`Total budget`, `Testing allowance`, `Decision deadline`)

| Campaign ID | Brief File | Brand / Campaign | Total Budget | Testing Allowance |
| --- | --- | --- | --- | --- |
| `campaign_01` | `ikea.md` | IKEA · Get the free wall-anchoring kit | USD 600 | Up to USD 300 |
| `campaign_02` | `target.md` | Target · Sell more Apple gifts | USD 650 | Up to USD 320 |
| `campaign_03` | `starbucks.md` | Starbucks · From ad click to first app order | USD 580 | Up to USD 280 |
| `campaign_04` | `cadbury.md` | Cadbury · Secret Santa Postal Service | USD 640 | Up to USD 320 |
| `campaign_05` | `postman.md` | Postman · Get more platform engineering guide downloads | USD 560 | Up to USD 280 |
| `campaign_06` | `att.md` | AT&T · Switch the whole household | USD 700 | Up to USD 350 |
| `campaign_07` | `dailyobjects.md` | DailyObjects · Sell the Stack Leatherette case | USD 460 | Up to USD 230 |
| `campaign_08` | `apple.md` | Apple · Get more shoppers to price a phone trade-in | USD 780 | Up to USD 390 |
| `campaign_09` | `samsung.md` | Samsung · Make the Galaxy switch feel easier | USD 620 | Up to USD 310 |
| `campaign_10` | `nvidia.md` | NVIDIA · Get infrastructure teams to download the AI factory guide | USD 800 | Up to USD 400 |
| `campaign_11` | `barnes-and-noble.md` | Barnes & Noble · Sell Calico Critters playsets through Barnes & Noble | USD 440 | Up to USD 220 |
| `campaign_12` | `ramp.md` | Ramp · Get finance teams to attend a Ramp AI-spend demo | USD 770 | Up to USD 380 |
| `campaign_13` | `fanout.md` | Fanout · Publish the first cross-post | USD 560 | Up to USD 280 |
| `campaign_14` | `draftkings.md` | DraftKings · Get football fans through their first app session | USD 600 | Up to USD 300 |
| `campaign_15` | `red-bull.md` | Red Bull · Get Red Bull into the festive shop | USD 720 | Up to USD 360 |
| `campaign_16` | `amul.md` | Amul · Bring people to a new Amul parlour | USD 450 | Up to USD 220 |
| `campaign_17` | `renault.md` | Renault · Get small fleets to a Kangoo test drive | USD 810 | Up to USD 420 |
| `campaign_18` | `amazon.md` | Amazon · Win the first Amazon Grocery basket | USD 640 | Up to USD 320 |
| `campaign_19` | `flipkart.md` | Flipkart · Turn a Flipkart app visit into a first order | USD 670 | Up to USD 330 |
| `campaign_20` | `nike.md` | Nike · Sell the Air Monarch IV on and off the field | USD 540 | Up to USD 270 |
| `campaign_21` | `puma.md` | PUMA · Turn early-access interest into a first PUMA app order | USD 740 | Up to USD 370 |
| `campaign_22` | `chagee.md` | CHAGEE · Sell the new tiramisu teas | USD 480 | Up to USD 240 |
| `campaign_23` | `stripe.md` | Stripe · Get merchants to complete their first Payment Link checkout | USD 620 | Up to USD 310 |
| `campaign_24` | `lovable.md` | Lovable · Get first-time builders to publish a working project | USD 600 | Up to USD 300 |
| `campaign_25` | `jbl.md` | JBL · Sell Soundgear Clips for everyday plans | USD 570 | Up to USD 280 |
| `campaign_26` | `bose.md` | Bose · Sell the Bose Coastal Collection before it sells out | USD 690 | Up to USD 340 |
| `campaign_27` | `hersheys.md` | Hershey’s · Sell the new HERSHEY’S Creme Bars | USD 620 | Up to USD 310 |
| `campaign_28` | `linkedin.md` | LinkedIn · Get B2B marketers to launch their first LinkedIn ad | USD 510 | Up to USD 250 |
| `campaign_29` | `cursor.md` | Cursor · Get developers to review their first Cursor agent change | USD 660 | Up to USD 330 |
| `campaign_30` | `github.md` | GitHub · Get more teams to complete a first GitHub Copilot app workflow | USD 530 | Up to USD 260 |

---

## 3. SQLite Database Schemas (8 Databases, 1 Table Each)

Note: None of the SQLite databases declare SQL `FOREIGN KEY` constraints (`PRAGMA foreign_key_list` is empty across all 8 files); relationships are enforced logically by ID naming and join keys.

### 3.1 `ads.sqlite` — Table `ads` (221 rows)
```sql
CREATE TABLE "ads" (
    ad_id TEXT PRIMARY KEY NOT NULL,
    campaign_id TEXT NOT NULL,
    ad_copy TEXT,
    cta TEXT,
    media_path TEXT NOT NULL DEFAULT '',
    ad_source TEXT NOT NULL CHECK (ad_source IN ('campaign','peer')),
    brand TEXT NOT NULL,
    UNIQUE (campaign_id, ad_id)
)
```
- **Keys:** PK `ad_id`; Unique `(campaign_id, ad_id)`.
- **Stats:** `207` `campaign` rows, `14` `peer` rows (across 10 peer brands: `Meesho`, `Ford Pro UK`, `Anker soundcore`, `Square`, `New Balance`, `Dunkin’`, `Gong cha Vietnam`, `Google Pixel`, `Lindt`, `Best Buy`). `8` ads have empty `media_path` (text-only ads).
- **Sample:** `('ad_28', 'campaign_06', 'Bring four eligible phones...', 'Shop Now', 'media/att/bring-your-phone-still-1448495016928983.jpg', 'campaign', 'AT&T')`.

### 3.2 `case_scopes.sqlite` — Table `case_scopes` (1,239 rows)
```sql
CREATE TABLE case_scopes (
    scope_id TEXT PRIMARY KEY NOT NULL,
    case_id TEXT,
    country TEXT NOT NULL,
    region TEXT,
    audience TEXT NOT NULL,
    platform TEXT NOT NULL,
    channel TEXT NOT NULL,
    device TEXT,
    os TEXT,
    language TEXT,
    age_band TEXT,
    eligible INTEGER CHECK (eligible IN (0,1)),
    max_spend_usd REAL CHECK (max_spend_usd >= 0),
    CHECK (case_id IS NOT NULL AND eligible IS NOT NULL
        OR case_id IS NULL AND eligible IS NULL AND max_spend_usd IS NULL)
)
```
- **Keys:** PK `scope_id`.
- **Stats:** `1,194` client scopes (`726` `eligible = 1`, `468` `eligible = 0`) covering all 500 scored `case_id`s (1–4 scopes/case, avg 2.13) and all 37 sample `case_id`s; `45` peer scopes (`case_id IS NULL`, `eligible IS NULL`, `max_spend_usd IS NULL`).
- **Sample:** `('scope_02', 'case_06', 'US', 'United States', 'platform engineering leads', 'Facebook', 'facebook_feed', 'mobile', 'iOS', 'en-US', '18+', 1, 74.0)`.

### 3.3 `delivery_report.sqlite` — Table `delivery_report` (2,155 rows)
```sql
CREATE TABLE delivery_report (
    delivery_id TEXT PRIMARY KEY NOT NULL,
    scope_id TEXT NOT NULL,
    delivery_date TEXT NOT NULL,
    impressions INTEGER NOT NULL CHECK (impressions >= 0),
    clicks INTEGER NOT NULL CHECK (clicks >= 0),
    interactions INTEGER CHECK (interactions >= 0),
    video_starts INTEGER CHECK (video_starts >= 0),
    spend_usd REAL NOT NULL CHECK (spend_usd >= 0),
    ad_id TEXT NOT NULL
)
```
- **Keys:** PK `delivery_id`; joins to `case_scopes(scope_id)` and `ads(ad_id)`.
- **Stats:** All 500 scored cases have 2–6 deliveries (avg 3.17). `45` deliveries are on peer scopes (`case_id IS NULL`) and correspond 1-to-1 with `ad_source = 'peer'`. `10` `(scope_id, ad_id)` pairs have 2 delivery rows on different dates. All `delivery_date <= as_of` for their associated case.
- **Sample:** `('delivery_01', 'scope_110', '2026-05-26', 6400, 168, 245, 1040, 72.0, 'ad_13')`.

### 3.4 `outcome_reports.sqlite` — Table `outcome_reports` (4,571 rows)
```sql
CREATE TABLE outcome_reports (
    report_id TEXT PRIMARY KEY NOT NULL,
    delivery_id TEXT NOT NULL,
    event TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN ('funnel','outcome')),
    count INTEGER CHECK (count >= 0),
    reported_on TEXT NOT NULL,
    settles_on TEXT,
    measurement_definition TEXT,
    CHECK (settles_on IS NULL OR (count IS NULL AND settles_on >= reported_on)),
    UNIQUE (delivery_id,event,reported_on)
)
```
- **Keys:** PK `report_id`; Unique `(delivery_id, event, reported_on)`; joins to `delivery_report(delivery_id)`.
- **Stats:** `2,289` `funnel` rows, `2,282` `outcome` rows; `62` rows with `count IS NULL` (pending, with `settles_on` populated); `522` rows have non-null `measurement_definition`. `167` `(delivery_id, event)` pairs have >1 row across `reported_on` dates (e.g., pending earlier + settled later, or revised counts!). **`54` rows have `reported_on > as_of`** and must be excluded at decision cutoff.
- **Sample:** `('outcome-report_02', 'delivery_01', 'first_fulfilled_attributed_app_order', 'outcome', 12, '2026-05-29', None, None)`.

### 3.5 `secondary_reports.sqlite` — Table `secondary_reports` (2,193 rows)
```sql
CREATE TABLE secondary_reports (
    report_id TEXT PRIMARY KEY NOT NULL,
    delivery_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    numerator INTEGER CHECK (numerator BETWEEN 0 AND denominator),
    denominator INTEGER CHECK (denominator >= 0),
    window_days INTEGER NOT NULL CHECK (window_days >= 0),
    reported_on TEXT NOT NULL,
    settles_on TEXT,
    CHECK (numerator IS NULL OR denominator IS NOT NULL),
    CHECK (settles_on IS NULL OR (numerator IS NULL AND settles_on >= reported_on)),
    UNIQUE (delivery_id,metric,reported_on)
)
```
- **Keys:** PK `report_id`; Unique `(delivery_id, metric, reported_on)`; joins to `delivery_report(delivery_id)`.
- **Stats:** `77` rows have `numerator IS NULL` (pending, with `settles_on` set). `76` `(delivery_id, metric)` pairs have >1 row across `reported_on` dates (revisions or pending -> settled). **`71` rows have `reported_on > as_of`**.
- **Sample:** `('secondary-report_01', 'delivery_01', 'seven_day_uninstall_rate', 3, 25, 7, '2026-06-03', None)`.

### 3.6 `ad_limits.sqlite` — Table `ad_limits` (792 rows)
```sql
CREATE TABLE ad_limits (
    limit_id TEXT PRIMARY KEY NOT NULL,
    scope_id TEXT NOT NULL,
    ad_id TEXT NOT NULL,
    max_spend_usd REAL CHECK (max_spend_usd >= 0),
    remaining_capacity INTEGER CHECK (remaining_capacity >= 0),
    effective_on TEXT NOT NULL,
    reported_on TEXT NOT NULL,
    reason TEXT NOT NULL,
    CHECK (max_spend_usd IS NOT NULL OR remaining_capacity IS NOT NULL)
)
```
- **Keys:** PK `limit_id`; joins to `case_scopes(scope_id)` and `ads(ad_id)`.
- **Stats:** `194` `(scope_id, ad_id)` pairs have >1 row across dates! **`116` rows have `reported_on > as_of` and `184` rows have `effective_on > as_of`**—cutoff filtering is critical to select only limits known and effective by `as_of`!
- **Sample:** `('ad-limit_01', 'scope_110', 'ad_12', 55.0, 12, '2026-06-05', '2026-06-05', 'Boston operations cleared up to $55 of additional spend for this placement and variant.')`.

### 3.7 `ab_tests.sqlite` — Table `ab_tests` (210 rows)
```sql
CREATE TABLE "ab_tests" (
    comparison_id TEXT NOT NULL,
    arm_id TEXT NOT NULL,
    delivery_id TEXT NOT NULL,
    assignment_method TEXT NOT NULL,
    changed_element TEXT NOT NULL,
    held_fixed TEXT NOT NULL,
    reported_on TEXT NOT NULL,
    PRIMARY KEY (comparison_id,arm_id,delivery_id)
)
```
- **Keys:** Composite PK `(comparison_id, arm_id, delivery_id)`; joins to `delivery_report(delivery_id)`.
- **Stats:** `98` distinct `comparison_id`s, all 2-arm comparisons (`arm_01`, `arm_02`). `14` arms span >1 `delivery_id` (requiring delivery pooling when appropriate). All `reported_on <= as_of`.
- **Sample:** `('ab-test_01', 'arm_01', 'delivery_01', ..., '2026-06-03')`.

### 3.8 `video_segment_metrics.sqlite` — Table `video_segment_metrics` (594 rows)
```sql
CREATE TABLE video_segment_metrics (
    segment_report_id TEXT PRIMARY KEY NOT NULL,
    delivery_id TEXT NOT NULL,
    segment_start_ms INTEGER NOT NULL CHECK (segment_start_ms >= 0),
    segment_end_ms INTEGER NOT NULL CHECK (segment_end_ms > segment_start_ms),
    playbacks_at_start INTEGER NOT NULL CHECK (playbacks_at_start >= 0),
    playbacks_at_end INTEGER NOT NULL CHECK (playbacks_at_end BETWEEN 0 AND playbacks_at_start),
    cta_clicks INTEGER CHECK (cta_clicks >= 0),
    reported_on TEXT NOT NULL
)
```
- **Keys:** PK `segment_report_id`; joins to `delivery_report(delivery_id)`.
- **Stats:** Covers `270` distinct `delivery_id`s. All `reported_on <= as_of`.
- **Sample:** `('video-segment_02', 'delivery_03', 3000, 4000, 690, 580, 36, '2026-05-28')`.

---

## 4. Data Relationships

```mermaid
erDiagram
    marketing_requests ||--|| campaign_briefs : "campaign_id"
    marketing_requests ||--o{ case_scopes : "case_id (client)"
    campaign_briefs ||--o{ ads : "campaign_id (campaign + peer)"
    case_scopes ||--o{ delivery_report : "scope_id"
    ads ||--o{ delivery_report : "ad_id"
    case_scopes ||--o{ ad_limits : "scope_id"
    ads ||--o{ ad_limits : "ad_id"
    delivery_report ||--o{ outcome_reports : "delivery_id"
    delivery_report ||--o{ secondary_reports : "delivery_id"
    delivery_report ||--o{ ab_tests : "delivery_id"
    delivery_report ||--o{ video_segment_metrics : "delivery_id"
```

### Key Join & Filtering Mechanics
1. **Request -> Scopes -> Deliveries:** A request's `case_id` links to `case_scopes.case_id`. Each `scope_id` carries market (`country`, `region`), audience, placement (`platform`, `channel`, `device`, `os`, `language`, `age_band`), `eligible` (`0` or `1`), and `max_spend_usd`. `delivery_report` connects `scope_id` to `ad_id` (`ads.sqlite`).
2. **Peer Ad Linkage:** Peer ads have `ads.ad_source = 'peer'` and share the target client's `campaign_id` in `ads.sqlite`, while their `delivery_report` rows point to peer `case_scopes` with `case_id IS NULL`. Peer ads are never eligible for budget allocation; they provide creative ideas and (when comparable) benchmarks.
3. **Cutoff (`as_of`) & Latest Snapshot:** Multiple `outcome_reports` and `secondary_reports` can exist for the same `(delivery_id, event)` or `(delivery_id, metric)` across `reported_on` dates, and some rows have `reported_on > as_of`. Filter `reported_on <= as_of` and take the latest `reported_on` snapshot per `(delivery_id, event/metric)`. Similarly, filter `ad_limits` by `reported_on <= as_of` and `effective_on <= as_of` (taking the most recent applicable limit).
4. **Pooling Multi-Delivery Arms / Scope-Ads:** When an `(ad_id, scope_id)` or an `ab_tests` arm has multiple `delivery_id`s, sum `spend_usd`, qualifying outcome `count`s, and secondary `numerator`/`denominator` across the valid deliveries (provided none is pending/missing or ineligible to pool).

---

## 5. Creative Media Analysis (`dataset/media/`)

- **Total Media Inventory:** **88 files** across **39 brand subdirectories**: **60 `.jpg` images** and **28 `.mp4` videos**.
- **Exact Coverage:** In `ads.sqlite`, `6` carousel ads (3 `DailyObjects` ads with 8 frames each; 3 `CHAGEE` ads with 3 frames each) store newline-separated (`\n`) lists of image paths in `media_path`. After splitting on `\n`, **every single `media_path` exists on disk (0 missing)** and **all 88 files on disk are referenced (0 orphaned)**. `8` ads are text-only (`media_path = ''`).
- **Image Properties:** Primarily JPEG RGB assets; common resolutions include `480x600` (22), `338x600` (16), `600x600` (13), `1080x1920` (2), `1080x1440` (1), plus a few custom aspect ratios (`600x396`, `720x1280`, `640x1136`, `512x386`, `512x452`).
- **Video Properties:** 28 `.mp4` files ranging from `189 KB` to `3.78 MB`.
- **Naming Convention:** `<brand>/<descriptive-slug>-<numeric-id>[ -01..-08 ].(jpg|mp4)` (e.g., `media/target/airpods-max-product-still-1136690552479592.jpg`, `media/ikea/wall-anchoring-dresser-1642332730796213.jpg`).
- **Inspected `dataset/media/amazon/` Assets (`campaign_18`):**
  1. `grocery-feeding-a-household-1075967455322605.mp4` (`396,607` bytes, `00:00–00:14`): Opens `00:00–00:02` at front door with Amazon Grocery bags ("spend less on all those vultures who eat your food"), `00:03–00:04` smartphone app screen ("Low prices, every day."), `00:05–00:10` kids in soccer jerseys at kitchen table ("No capicola?"), `00:11–00:14` grocery bag end-card ("Spend less. Smile more."). Linked to `ad_81`, `ad_83`, `ad_170`, `ad_221`.
  2. `grocery-fiber-staples-1651592216504856.mp4` (`366,430` bytes, `00:00–00:14`): Shares the exact `00:00–00:04` doorway + phone opening and `00:11–00:14` closing, but `00:05–00:10` shows a woman with coffee and her husband drinking green juice ("his latest health kick... This colon's not gonna cleanse itself"). Linked to `ad_82`, `ad_84`, `ad_220`.
- **Other Representative Assets Inspected:**
  - `media/target/airpods-max-product-still-1136690552479592.jpg`: Clean studio shot of white wireless earbuds on white background (note filename vs product visual—inspecting actual pixels prevents filename assumptions!).
  - `media/ikea/wall-anchoring-dresser-1642332730796213.jpg`: Woman pointing to a tipping white 4-drawer chest with text overlay `"Anchoring furniture keeps homes safer"`.
  - `media/chagee/tiramisu-teas-1-1714832280077078-01.jpg`: Polaroid-style single Da Hong Pao milk tea cup with callouts `"layered, creamy, indulgent"`, `"silky cap & cocoa dusting"`, `"tiramisu Base"`, `"Da Hong Pao tea"`.
  - `media/meesho/first-order-offer-953573607005202.jpg`: Product flat-lay of a red/white/gold traditional outfit on white background (peer ad for Flipkart `campaign_19`).
- **Multimodal Signal in Scored Requests:** Out of 500 scored requests, **100** mention video/timestamp/opening/segment, **63** mention image/still/carousel/frame/visuals, **111** mention copy/headline/CTA/wording, **113** reference A/B tests/comparisons, and **20** reference peer/competitor ads.

---

## 6. Required Output Schema (`output.csv`)

Exact header from `dataset/output.csv` and `problem_statement.md` (UTF-8, LF line endings, single-line compact JSON in `_json` cells, `[]` when empty, JSON `null` for pending/undefined, numeric `0` for measured zero):

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

| Column | Required JSON Structure & Observed Fields (`output_json.md` & `sample_output.csv`) |
| --- | --- |
| `case_id` | String matching `marketing_requests.csv` (`500` rows). |
| `allocations_json` | Array of `{"ad_variant_id": "<ad_id>", "scope": {"scope_id": "<scope_id>"}, "allocation_usd": <number>}`. Empty `[]` if no eligible/compliant option exists. |
| `unallocated_budget_usd` | Numeric USD (`budget_usd - sum(allocation_usd)`). Note: proposed future A/B test budgets are **not** deducted from rollout `unallocated_budget_usd`. |
| `decision_metrics_json` | Array of per-`(ad_variant_id, scope_id)` records: `{"ad_variant_id", "scope": {"scope_id"}, "spend_usd", "qualifying_outcomes", "primary": {"name", "value", "unit", "status"}, "secondary": {"name", "value", "unit", "status", "operator", "limit", "meets_limit", [optional "numerator", "denominator"]}}`. Statuses: `confirmed`, `pending`, `unavailable`, `partial_window`, `projected`. `meets_limit` is `true`, `false`, or `null`. |
| `creative_recommendations_json` | Array of `{"ad_variant_id": <str or null>, "element": <str>, "proposed_change": <str>, [optional "reference", "reason", "source_id"]}`. Cite exact timestamp (`00:03–00:04`), image detail, or copy line when applicable. |
| `comparisons_json` | Array of test objects (`arms`, `varied`, `held_fixed` as lists of strings). **Completed:** `"status": "analyzed"`, `"comparison_id": "ab-test_XX"`, `"finding"`. **Proposed:** `"status": "proposed"`, `"comparison_id": null`, `"decision_rule"`, plus `"estimated_cost_usd"`, `"available_for_test_usd"`, `"fits_budget"`, and (when a result deadline is given) `"fits_deadline"`. |
| `evidence_refs_json` | Array of `{"source_id": "<id>", "detail": "<supported claim>"}` referencing `case_XX`, `scope_XX`, `delivery_XX`, `outcome-report_XX`, `secondary-report_XX`, `ad-limit_XX`, `ab-test_XX`, `video-segment_XX`, or `ad_XX`. |
| `rationale` | Concise plain-text summary explaining how the plan satisfies the objective, budget, limits, pending cutoffs, and creative/test recommendations. |

---

## 7. Business Rules & Constraints

1. **Cutoff Discipline (`as_of` & `decision_deadline`):**
   - Never use `outcome_reports`, `secondary_reports`, or `ad_limits` with `reported_on > as_of` (or `ad_limits` with `effective_on > as_of`).
   - Pending reports (`count IS NULL` or `numerator IS NULL`) cannot confirm eligibility for today's rollout. If `settles_on > decision_deadline`, note that the result arrives too late for the current decision; if `settles_on <= decision_deadline`, note when it can be revisited.
2. **Scope & Spend Constraints:**
   - Only allocate to scopes with `eligible = 1` (never `eligible = 0` or peer scopes `case_id IS NULL`), and never allocate to `ad_source = 'peer'`.
   - For each `(ad_id, scope_id)` allocation:
     - `allocation_usd <= scope.max_spend_usd` (summed across ads in that scope if multiple ads share a scope).
     - `allocation_usd <= ad_limit.max_spend_usd` (if an active limit exists by `as_of`).
     - If `ad_limit.remaining_capacity` is present, cap spend/units accordingly (and if `max_spend_usd = 0` or `remaining_capacity = 0`, allocation must be `0` / excluded).
     - `sum(allocations) + unallocated_budget_usd == budget_usd`.
3. **Objectives & Metric Calculations:**
   - `cost_per_outcome`: Minimize `spend_usd / qualifying_outcomes` (if `qualifying_outcomes == 0`, primary `value` is `null` / `unavailable`, and do not fund).
   - `max_confirmed_outcomes`: Maximize `qualifying_outcomes` (or projected outcomes if specified) within budget/caps and secondary limit.
   - `net_value`: Maximize `qualifying_outcomes * (unit_value - incentive_cost_usd) - spend_usd`. Crucially, in 16 of 52 scored `net_value` requests, `outcome_value_usd` is blank in the CSV because ad-specific signed contribution values or projection formulas (e.g., `floor(reservation_price * outcomes / spend)`) are specified inside `question`.
4. **Secondary Metric Guardrail:**
   - Rate = `(numerator / denominator) * 100`.
   - Enforce `rate <= secondary_limit_pct` (490 scored cases) or `rate >= secondary_limit_pct` (10 scored cases), inclusive of exact equality (`<=` / `>=`). If `status != 'confirmed'` (e.g., `pending` or `denominator == 0`), `meets_limit = null` and the placement cannot be treated as confirmed-compliant unless explicitly instructed otherwise.
5. **Comparison & Creative Attribution Rules:**
   - Only credit a specific creative element (e.g., image framing vs flavor, copy line vs discount offer) if the A/B test or comparison isolated that single factor; if multiple factors varied, state the confounding clearly and propose an isolated follow-up test.
   - When test arm costs/fees are stated in `question`, compute `estimated_cost_usd = arm_1 + arm_2 + fees`, compare to `available_for_test_usd = unallocated_budget_usd`, and set `fits_budget` (and `fits_deadline` if a test-result deadline is specified).

---

## 8. Recommended AI Agent Architecture

A **hybrid deterministic + multimodal LLM agent** architecture is strongly recommended rather than a pure LLM-over-SQL approach:

1. **Deterministic Data & Constraint Engine (Python / SQLite Tooling):**
   - Loads all 8 SQLite DBs + `campaign_briefs/*.md` + `marketing_requests.csv`.
   - Enforces strict `as_of` cutoff filtering (`reported_on <= as_of`, `effective_on <= as_of`), selects latest snapshots per `(delivery_id, event/metric)`, joins `case_scopes` -> `delivery_report` -> `ads` -> `outcome_reports` / `secondary_reports` / `ad_limits` / `ab_tests` / `video_segment_metrics`.
   - Computes exact `cost_per_outcome`, `net_value` (with CSV fields or parsed question-level overrides), `max_confirmed_outcomes`, secondary rates (`numerator/denominator * 100`), `meets_limit`, and eligible spend headroom (`min(scope.max_spend_usd, ad_limit.max_spend_usd, remaining_budget)`).
   - Tracks every `source_id` touched so `evidence_refs_json` is 100% grounded.
2. **Precomputed Multimodal Creative Cache (Offline / Per-Asset Caching):**
   - Only **88 media files** exist across the entire dataset (60 `.jpg`, 28 `.mp4`), reused across 221 ads and 537 total requests!
   - Pre-index every unique `media_path` once (vision inspection of all `.jpg` stills/carousels and timestamped frame + audio transcription of all `.mp4` videos) into a deterministic JSON creative catalog keyed by `ad_id` / `media_path`. This avoids repeated VLM video/image calls across 500 requests, cutting token usage and latency dramatically.
3. **LLM Reasoning & Synthesis Layer (Per-Case Orchestration):**
   - Receives the deterministic case dossier (request metadata, campaign brief, computed `decision_metrics`, eligibility/cap matrix, `ab_tests` summaries, `video_segment_metrics`, and cached creative descriptions for relevant campaign + peer ads).
   - Handles: (a) question-specific nuances (e.g., per-ad signed contribution terms in `question`, reservation-price projections, specific analytical sub-questions in `rationale`), (b) optimal allocation selection within deterministic bounds, (c) `creative_recommendations_json`, (d) `comparisons_json` (confounding detection & proposed test design + cost/deadline checks), and (e) concise `rationale` + `evidence_refs_json`.
   - Tracks exact model calls, input/output tokens, and estimated USD cost per request for `evaluation/usage_report.md`.
4. **Deterministic Post-Generation Verifier & Repair Loop:**
   - Validates JSON syntax, schema keys, budget reconciliation (`sum(allocations) + unallocated == budget_usd`), scope eligibility (`eligible == 1`, `ad_source == 'campaign'`), scope/ad spend caps, secondary limit compliance, and `source_id` existence before finalizing each row; retries/repairs on any deterministic check failure.

---

## 9. Recommended Evaluation Architecture

Implement `code/evaluation/main.py` to evaluate both the **37 sample cases** (against `sample_output.csv` + rules) and all **500 scored agent traces** (producing `evaluation/evaluation.md` and `evaluation/usage_report.md`):

1. **Evidence Checks (Deterministic):**
   - Did the trace/output retrieve the correct `campaign_brief`, all `case_scopes` for `case_id`, and `delivery_report`s?
   - Were all `outcome_reports`, `secondary_reports`, and `ad_limits` filtered by `reported_on <= as_of` (and `effective_on <= as_of`)?
   - Does every `source_id` in `evidence_refs_json` exist in the dataset and belong to the case (or its campaign's peer/ab-test records)?
2. **Reasoning Checks (Deterministic + LLM-as-Judge):**
   - Recompute `primary.value`, `secondary.value`, `meets_limit`, and `status` directly from SQLite and assert exact numeric/status match against `decision_metrics_json`.
   - Verify `comparisons_json` accurately cites `ab-test_XX` metrics, pooling, and confounding when an A/B test exists, and verifies `estimated_cost_usd`, `available_for_test_usd`, `fits_budget`, and `fits_deadline` when test pricing/dates are requested.
   - Verify creative claims (`creative_recommendations_json`) cite valid `ad_id`s, `video-segment_XX` bounds, or actual creative copy/visual elements.
3. **Decision Checks (Deterministic):**
   - Header, row count (500), and `case_id` 1-to-1 coverage.
   - Every allocation uses `eligible = 1` scope and `ad_source = 'campaign'` ad.
   - `sum(allocations) + unallocated_budget_usd == budget_usd` (within floating-point tolerance).
   - Every allocation respects `scope.max_spend_usd` and `ad_limits` (`max_spend_usd`, `remaining_capacity`).
   - Every funded `(ad_variant_id, scope_id)` has `secondary.meets_limit == true` and aligns with the request's `objective`.

---

## 10. Risks, Missing Information & Implementation Priorities

### Key Risks & Pitfalls Discovered
1. **Future-Date Leakage (`as_of` Cutoff):** 54 `outcome_reports`, 71 `secondary_reports`, 116 `ad_limits` (`reported_on`), and 184 `ad_limits` (`effective_on`) occur *after* `as_of`. Missing this filter invalidates decisions.
2. **Multi-Snapshot Revisions:** 167 `(delivery_id, event)` pairs and 76 `(delivery_id, metric)` pairs and 194 `(scope_id, ad_id)` limit pairs have multiple rows over time. Always pick the latest row `<= as_of`.
3. **Hidden Economic Terms in `question` Text:** 16 of 52 scored `net_value` cases leave `outcome_value_usd` blank and specify per-ad signed contribution amounts, reservation pricing, or rounding rules inside `question`.
4. **Newline-Delimited Carousel `media_path`s:** 6 carousel ads store `\n`-separated paths in `ads.media_path`; naive file-existence checks fail unless split on `\n`.
5. **Confounded A/B Tests & Peer Ads:** Some A/B tests vary multiple elements at once (e.g., `ab-test_32` changes both flavor and cup count), and peer ads may bundle extra discounts (`ad_91` Meesho).

### Implementation Priorities
1. **P0 — Deterministic Data Layer & Cutoff Engine:** Build and unit-test SQLite query + cutoff + metric/cap calculation against all 37 `sample_output.csv` cases.
2. **P1 — Multimodal Creative Cache:** Inspect and cache descriptions/transcripts/timestamps for all 88 media assets once.
3. **P2 — Agent Orchestrator & Question Parser:** Handle all 3 objectives (`cost_per_outcome`, `net_value` including prose terms & `incentive_cost_usd`, `max_confirmed_outcomes`), test cost/deadline feasibility, and schema-strict JSON generation.
4. **P3 — Evaluator & Sample Calibration:** Build `code/evaluation/main.py`, verify near-100% agreement on the 37 sample cases, then run on the 500 scored requests and generate `evaluation/evaluation.md` and `evaluation/usage_report.md`.
5. **P4 — Packaging & Trace Hygiene:** Maintain `log.txt` per `AGENTS.md` throughout development and verify `output.csv`, `code.zip`, and `chat_transcript.zip` before submission.

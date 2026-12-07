# Task: Author 300 Realistic Financial Assistance Stories (`seed/long_stories.jsonl`)

You are generating synthetic, realistic first-person financial assistance request stories for a UAE charity assistance office demo and structured-extraction benchmark.

You have been provided with `seed/story_briefs.jsonl` (300 JSONL lines, `B0001` through `B0300`). Read it carefully and write **one natural, human-sounding story for each brief**, delivered in batches of 25 as valid JSONL.

---

## 1. Input Schema (`seed/story_briefs.jsonl`)

Each line is one JSON object:
```json
{
  "brief_id": "B0001",
  "request_id": "5b6dac39-215e-5847-bdd3-260f4766f585",
  "lang": "en",
  "length": "medium",
  "style": "letter",
  "facts": {
    "cause.event_date": "2024-12-14",
    "cause.primary_cause": "accident",
    "employment.employment_status": "employed",
    "household.children_count": 0,
    "household.marital_status": "single",
    "housing.housing_tenure": "owned"
  },
  "omit": ["housing.emirate", "employment.monthly_income_aed", "housing.eviction_risk"],
  "documents": [
    "a white sedan with heavy front-end crash damage parked on a road shoulder",
    "close-up of the same white sedan's crushed driver door and shattered window",
    "a printed 'Traffic Accident Report / تقرير حادث مروري' form with a diagram box and an official stamp"
  ]
}
```

Field definitions:
- `brief_id`: `"B0001"` .. `"B0300"`
- `request_id`: UUID string (copy verbatim)
- `lang`: `"en"` (English) or `"ar"` (UAE / Gulf Arabic)
- `length`: target word count band:
  - `"short"`: **40–80 words**
  - `"medium"`: **100–160 words**
  - `"long"`: **180–300 words**
- `style`:
  - `"letter"`: formal or polite personal appeal addressed to the charity office / Sheikh's office
  - `"facebook_post"`: heartfelt community / social-media style post asking for support
  - `"voice_note"`: conversational spoken-style transcript (natural pauses/phrasing, as if recorded on WhatsApp)
  - `"terse"`: direct, brief, no-frills factual appeal
- `facts`: dictionary of ground-truth `section.field` values that **MUST** appear in the story
- `omit`: list of `section.field` names that **MUST NOT** be mentioned or hinted at (used to test null extraction)
- `documents`: list of attached document/photo descriptions (empty `[]` if none)

---

## 2. Output Schema (`seed/long_stories.jsonl`)

Each output line must be a single valid JSON object (one line per brief, no pretty-printing):
```json
{"brief_id": "B0001", "request_id": "5b6dac39-215e-5847-bdd3-260f4766f585", "lang": "en", "text": "..."}
```
- Preserve `brief_id`, `request_id`, and `lang` **verbatim** from the input brief.
- Escape all internal quotes and keep each JSON object on **one line** (no raw unescaped newlines inside `"text"`).

---

## 3. Hard Quality Rules (Non-Negotiable)

1. **NO template scripts, NO formulaic boilerplate, NO key-value dumping.**
   - Every story must read like a real individual wrote or spoke it from their own life.
   - Vary openings, sentence structure, tone, and transitions across stories. Never reuse the same stock opener/closer across multiple briefs.
   - **NEVER** write field-label phrasing such as:
     - *"the main reason is accident"*
     - *"my work status is employed"*
     - *"my marital status is single"*
     - *"my eviction risk status is none"*
     - *"the amount I am requesting in AED is 1480"*
     - semicolon-separated lists of attributes
   - Express negative/zero facts naturally in human prose:
     - `household.children_count: 0` → *"I don't have any children"* / *"لا يوجد لدي أطفال"*
     - `housing.eviction_risk: "none"` → *"thankfully I am not facing eviction"* / *"ولله الحمد لا أواجه خطر الإخلاء"*
     - `housing.housing_tenure: "owned"` → *"I live in my own home"* / *"أسكن في بيت ملك"*

2. **100% Natural UAE / Gulf Arabic for `lang: "ar"`:**
   - **ZERO untranslated English words or enum keys** anywhere in Arabic stories! Never output `Teacher`, `divorced`, `business failure`, `ajman`, `none`, `renting`, `employed`, or `AED` inside Arabic text.
   - Translate every value naturally into UAE/Gulf Arabic:
     - `Teacher` → `معلم` / `معلمة`
     - `divorced` → `مطلق` / `مطلقة`
     - `business_failure` → `تعثر مشروعي` / `خسارة مشروعي التجاري`
     - `ajman`, `sharjah`, `dubai`, `abu_dhabi`, `ras_al_khaimah`, `fujairah`, `umm_al_quwain` → `عجمان`, `الشارقة`, `دبي`, `أبوظبي`, `رأس الخيمة`, `الفجيرة`, `أم القيوين`
     - `renting` → `مستأجر` / `أدفع إيجار`
     - `AED` → `درهم` (use standard digits like `5,300` or `5300`)
   - Match the `style`:
     - `voice_note`: natural spoken Emirati/Gulf dialect (*"السلام عليكم، حبيت أشرح لكم وضعي بصراحة..."*)
     - `letter`: respectful formal Arabic (*"السلام عليكم ورحمة الله وبركاته، أتقدم إلى مكتبكم الكريم..."*)
     - `facebook_post`: warm personal narrative (*"السلام عليكم جميعاً، أمرّ بظرف صعب هالفترة..."*)
     - `terse`: concise, clear Arabic (*"أتقدم بطلب مساعدة بخصوص..."*)

3. **Strict Fact Rules:**
   - **Include EVERY fact in `brief.facts`** with exact numbers and dates:
     - Amounts: keep exact integers (e.g., `5300` or `5,300`, `7010` or `7,010`, `1480` or `1,480`). Never round or alter.
     - Dates: keep exact date (e.g., `2024-12-14` or `14 December 2024` / `14 ديسمبر 2024`).
     - Health conditions / debts / occupations / emirates: state clearly and naturally.
   - **NEVER mention any field in `brief.omit`:**
     - If `housing.emirate` is in `omit`, do NOT mention any emirate or city.
     - If `employment.monthly_income_aed` is in `omit`, do NOT mention salary/income figures.
     - If `housing.eviction_risk` is in `omit`, do NOT mention eviction or landlord warnings.
     - If `household.children_count` is in `omit`, do NOT mention having or not having children.
     - If `household.marital_status` is in `omit`, do NOT mention being married/single/divorced/widowed.
     - If `cause.event_date` is in `omit`, do NOT mention when the event happened.
     - If `need.amount_stated_aed` is in `omit`, do NOT state a requested AED figure.
   - **Do NOT invent checkable facts:** never make up extra AED amounts, dates, hospital/employer names, medical diagnoses, debts, family members, or document names that are not in `facts` or `documents`.
   - **Documents:** when `documents` is non-empty, naturally weave in that you attached those items in plain human wording (e.g., *"I've attached photos of the damaged car along with the official traffic accident report"*) without pasting the raw caption strings word-for-word.

4. **Word Count Bands (Strict):**
   - `short`: **40–80 words**
   - `medium`: **100–160 words**
   - `long`: **180–300 words**

---

## 4. Good vs. Bad Examples

### Example 1 — `B0001` (`en`, `letter`, `medium`)
- **BAD (rejected):**
  > *"To the respected office, I am writing to ask you to review my request. The details of my situation are these: the event date is 2024-12-14; the main reason is accident; my work status is employed; the number of children in my household is 0; my marital status is single; my housing arrangement is owned."*
- **GOOD (expected quality):**
  > *"Dear Sir or Madam, I am writing to respectfully ask for your support following a serious car accident I was involved in on 14 December 2024. Although I am currently employed, single with no children, and live in my own home, the collision left my white sedan badly damaged and the unexpected repair costs have overwhelmed my budget. I have attached two photos showing the crushed driver's side door, shattered window, and front-end impact on the roadside, along with a stamped copy of the official traffic accident report. Any assistance your office can offer to help me get back on the road safely would mean a great deal to me. Thank you for considering my request."* (114 words)

### Example 2 — `B0003` (`ar`, `voice_note`, `medium`)
- **BAD (rejected):**
  > *"تفاصيل وضعي هي أن السبب الرئيسي هو business failure؛ دخلي الشهري بالدرهم هو 5300؛ مهنتي هو Teacher؛ حالتي الاجتماعية هو divorced؛ الإمارة التي أسكن فيها هو ajman..."*
- **GOOD (expected quality):**
  > *"السلام عليكم، حبيت أسجل لكم هالرسالة الصوتية وأشرح وضعي بكل صراحة. أنا أشتغل معلم في عجمان، ومطلق، وأسكن في شقة بالإيجار، والحمد لله وضعي مع المالك مستقر وما عندي أي إنذار أو خطر إخلاء حالياً. دخلي الشهري 5,300 درهم، لكن للأسف تعثر مشروع البقالة الصغير اللي كنت فاتحه ووقفت المبيعات تقريباً والرفوف صارت شبه فاضية، وهذا سبب لي ضغط مالي كبير فوق التزاماتي. أحتاج مساعدة بمبلغ 7,010 درهم عشان أقدر أغطي التزامات البضاعة وأوقف على رجلي من جديد. أرفقت لكم صورة المحل وفاتورة المورد مع الرخصة التجارية لتوضيح الصورة كاملة. جزاكم الله خير مقدماً."* (106 words)

---

## 5. Batching Workflow (CRITICAL — Follow Exactly)

Because 300 rich stories exceed one chat output, **generate exactly 25 briefs per response** in order:
- **Batch 1:** `B0001`–`B0025`
- **Batch 2:** `B0026`–`B0050`
- ...
- **Batch 12:** `B0276`–`B0300`

### Response format for every batch:
1. Output **ONLY** one fenced `jsonl` code block containing the **25 valid JSONL lines** for that batch.
2. Follow it with a single footer line:
   `Batch X/12 complete (B0001–B0025). Reply "continue" for Batch X+1.`
3. **Never** skip briefs, **never** truncate with `...`, **never** write a Python script instead of authoring the prose directly.
4. Before emitting each line, double-check:
   - Every `facts` value/number/date is included naturally.
   - Zero `omit` fields are mentioned.
   - Zero English words appear in `"ar"` stories.
   - Word count is strictly inside the brief's `short` (40–80) / `medium` (100–160) / `long` (180–300) range.

**Start now with Batch 1 (`B0001`–`B0025`).**

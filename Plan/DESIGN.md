# People Assistance: UI Design Notes

Source: 5 mobile screenshots in `design/` (a sample, not every screen). Domain context only; this phase has no UI. Values below are copied from the mock-ups; names and numbers are placeholders in the design itself. Long IDs are shown as format only.

## 1. Purpose
A mobile app for a charity office. Staff record assistance requests for beneficiaries in three types (Cash, Office, Medical), watch their status, and see how much each person has received. A manager variant filters and reviews the same list.

## 2. Screens

### 2.1 `Main screen.jpg` (requester / data-entry home)
**Who:** requester or data-entry user. Evidence: header shows a person name ("Khalid Abdulla", with search and bell icons), and each type card has a "+ Add New" button. No approver controls.
Top to bottom:
- Status bar (1:47), avatar (man in white ghutra on green circle), name, search icon (blue), bell icon (blue).
- "Total Assistance" label, **AED 30,550.00** (large). Right: date chip with calendar icon, "Today Sep, 03".
- Divider, section title "Assistance Types".
- Three white cards, each with a round icon, label and a "+ Add New" outlined pill button: **Cash** (purple, banknote icon), **Office** (orange/amber, office chair icon), **Medical** (green, shield-cross icon).
- Group header "Today" with count badge `5`, and a filter/sliders icon (blue) on the right.
- Request cards (avatar, name, amount right-aligned, then `Category . reference . status pill`):
  | Name | Category | Amount | Status |
  |---|---|---|---|
  | Abdullah Saleem Sheikh | Cash | AED 1,000 | IN PROGRESS |
  | Ali Mohammad | Medical | (none shown) | APPROVED |
  | George Fernandis | Office | AED 1,500 | ON HOLD |
  | Abdul Majeed | Cash | AED 2,500 | IN PROGRESS |
  | 5th row hidden by nav bar (red "OM" avatar; amount ends "500") | | | blue pill |
- Floating dark bottom nav bar, 4 icons, no labels: grid (home), list (requests), people (beneficiaries), gear (settings). Labels inferred.
- Pill colours: IN PROGRESS blue text on light blue; APPROVED green on light green; ON HOLD red on light red.
- Avatars: photo, or initials on a coloured circle (red "OM") when no photo.

Fields: person name, request category, amount (AED, thousands separator, no decimals in lists), request reference `AssistanceReq/2025/1/7` (same string on every row, so a placeholder), status, avatar photo, group date label, group count.
Actions: Add New per type; search; notifications; date chip; filter icon; tap row (inferred); nav.

### 2.2 `Main screen approver.jpg` (manager home)
**Who:** approver/manager. Evidence: header says "Manager" (no personal name), no "+ Add New" buttons, type cards are titled "Filter Assistance Types" (they filter, not create), and the list contains the **PENDING** status, which is the state awaiting a decision. (Approve/reject controls are not visible; inferred to be on the detail screen.)
Top to bottom:
- Avatar (same icon), "Manager", bell only (no search icon).
- "Total Assistance" **AED 30,550.00**; right: a bare calendar icon button (no date text).
- Title "Filter Assistance Types"; Cash / Office / Medical cards, same icons and colours, no buttons (shorter cards).
- "Today" badge `5`, filter icon.
- Rows, all with reference `AssistanceReq/2025/1/7`:
  Abdullah Saleem Sheikh, Cash, AED 1,000, IN PROGRESS; Ali Mohammad, Medical, no amount, APPROVED; George Fernandis, Office, AED 1,500, **PENDING** (amber on light amber; the requester screen shows the same row as ON HOLD); Abdul Majeed, Cash, AED 2,500, IN PROGRESS; Omar Al-Mansoori, Office, AED 1,500, APPROVED (listed twice, red "OM" initials avatar).
- No bottom nav visible in this shot.

### 2.3 `listing.jpg` (Assistance Requests list)
**Who:** shared list; the status tabs fit both roles. Which role is not determinable (no header identity). Row mix matches the requester screen (George = ON HOLD).
- Centered title "Assistance Requests".
- Segmented control: **All** (selected, white) | **In Progress** | **On Hold**. No Approved/Pending/Rejected tab.
- Group "Today" badge `5`: same five rows as 2.1 (Omar Al-Mansoori, Office, AED 1,500, APPROVED is the fifth).
- Group "Yesterday" badge `8`: Abdullah Saleem Sheikh (Cash, AED 1,000, IN PROGRESS, blue "AS" initials avatar); Ali Mohammad (purple "AM" avatar, row partly hidden by nav, pink pill visible, so probably ON HOLD or similar); George Fernandis (Office, AED 1,500, **PENDING**, green "GF" avatar); Abdul Majeed (Cash, AED 2,500, IN PROGRESS); Omar Al-Mansoori (Office, AED 1,500, APPROVED). Only 5 of the 8 are visible.
- Bottom nav bar, with the list icon as the current tab (inferred).
Date grouping: Today, Yesterday (older groups presumably by date, inferred). Count badge = requests in that day.
Note: the same person appears with a photo on one screen and initials on another.

### 2.4 `Profile.jpg` (Beneficiary Profile)
**Who:** staff view (requester or approver; not distinguishable). It is a view of one person, with no edit or add buttons visible.
- Back arrow (blue), title "Beneficiary Profile".
- Large round photo, name "Abdullah Saleem Sheikh", then `784-1990-NNNNNNN . Egypt` (Emirates ID format `784-YYYY-NNNNNNN-C`; the mock shows 3 groups, no check digit; then nationality).
- Time chips: **All Time** (selected, grey) | 7 days | 30 days | 90 days | calendar icon (custom range, inferred).
- Summary card: "Total Assistance Amount" **AED 12,500.00**. Donut chart with centre "Requests **18**" and three legend rows (colour = category):
  | Category | Count badge | Amount |
  |---|---|---|
  | Cash (purple) | 4 | AED 5,000 |
  | Office (orange) | 9 | AED 3,500 |
  | Medical (green) | 5 | "-" (dash, no amount) |
  Counts sum to 18. Amounts sum to 8,500, not 12,500 (see section 7).
- Divider, "Assistance Requests" badge `18`, search icon.
- Category tabs: **All** | Cash | **Office Help** | Medical. (Tab says "Office Help"; the card and rows say "Office".)
- Rows (all this person): Cash AED 1,000 IN PROGRESS; Office AED 500 APPROVED; Medical (no amount) APPROVED; Cash AED 1,000 IN PROGRESS; Cash AED 1,000 IN PROGRESS. Reference again `AssistanceReq/2025/1/7`.
Actions: back, change time chip, pick date range, filter by category tab, search requests, tap row.

### 2.5 `Submitted.jpg` (actually "Request Detail", not a confirmation screen)
**Who:** viewer of one submitted request (could be either role). The file name suggests "submitted", but the screen is a read-only detail with status "In Progress". No confirmation message, no Approve/Reject buttons visible (the page continues below the fold; they may exist).
- Back arrow, title "Request Detail", section "Request Details".
- Status card (blue border, light blue): label "Status", value **In Progress** (blue). Title case here; pills in lists are upper case.
- Beneficiary card: photo, name, `784-1990-NNNNNNN . Egypt`, chevron (opens the profile).
- Field list:
  | Label | Example |
  |---|---|
  | Sub Category | Cash Assistance - Ummrah |
  | Beneficiary | Abdullah Saleem Sheikh |
  | Assistance Type | Cash |
  | Description | Cash for family emergency |
  | Assistance Amount | AED 1000 |
  | Payment Source | PV/202412/001 (payment voucher, `PV/YYYYMM/NNN`) |
  | Created on | 17 Dec, 24 - 10:23 AM |
  | Request ID | AssistanceReq/2025/1/7 |
- "Attachments": two thumbnails of an ID card photo (more below the fold).
Actions: back, open beneficiary profile, open attachment.

## 3. Flow
```mermaid
flowchart LR
  A[Main: requester] -->|Add New Cash/Office/Medical| F[New request form - NOT SHOWN]
  F -->|submit| D[Request Detail, status In Progress]
  A -->|Today list / nav list icon| L[Assistance Requests listing]
  L -->|tap row| D
  A -->|tap row, inferred| D
  D -->|beneficiary card| P[Beneficiary Profile]
  P -->|tap row| D
  M[Main: manager] -->|filter type, tabs| L
  M -->|tap Pending row, inferred| D
  D -->|approve / reject / hold, inferred, not shown| S[Approved / On Hold / Rejected]
```
Seen: main to list to detail to profile (the beneficiary chevron and the back arrows). Inferred: the form step, approver actions, who changes status, how Pending turns into In Progress. The "Submitted" screen is probably what the user lands on after submit, showing In Progress.

## 4. Vocabulary (exact UI words)
- App concepts: **Total Assistance**, **Total Assistance Amount**, **Assistance Types**, **Filter Assistance Types**, **Assistance Requests**, **Assistance Amount**, **Assistance Type**, **Beneficiary Profile**, **Beneficiary**, **Request Detail(s)**, **Request ID**, **Sub Category**, **Description**, **Payment Source**, **Created on**, **Attachments**, **Requests** (donut centre), **Manager**.
- Categories: **Cash**, **Office** (card, row, legend), **Office Help** (profile tab only), **Medical**.
- Statuses (pills, UPPER CASE): **IN PROGRESS**, **APPROVED**, **ON HOLD**, **PENDING**. Detail screen: "In Progress". List tabs: All, In Progress, On Hold.
- Time: **Today**, **Yesterday**, **All Time**, **7 days**, **30 days**, **90 days**, "Today Sep, 03" date chip, date format `17 Dec, 24 - 10:23 AM`.
- Money: `AED 30,550.00` (totals, 2 decimals), `AED 1,000` (lists), `AED 1000` (detail, no separator), `-` for none.
- Action words: **Add New**, filter, search.
- Reference: `AssistanceReq/YYYY/N/N`; voucher `PV/YYYYMM/NNN`; Emirates ID `784-YYYY-NNNNNNN`.
- Not used anywhere: "grant", "refund", "paid", "rejected", "cancelled", "budget". The chatbot should say "assistance" and "request", and "received" for money, not "grant".

## 5. Design vs current data model
Guide section 2: people, purchases, refunds, budgets; category cash/medical/work; status pending/approved/partially_approved/rejected/paid/cancelled; amounts requested/approved/paid; `requested_at/decided_at/paid_at`.

| UI field / concept | Current data model | Verdict | Suggestion |
|---|---|---|---|
| Category "Office" / "Office Help" | `work` | Mismatch (naming) | Keep `work` in the DB; add display map work to "Office" and accept "office", "office help", "work" as synonyms in the prompt/validator. |
| Category Cash, Medical | `cash`, `medical` | Match | None. |
| Status IN PROGRESS | no equivalent; closest `pending` (not yet decided) | Mismatch | Decide meaning (see section 7). Best guess: UI "In Progress" = `pending`. Map it in the answer layer; do not add a status unless the owner wants it. |
| Status PENDING | `pending` | Match name, ambiguous | Same unknown: PENDING vs IN PROGRESS may be two stages (new vs being processed). |
| Status APPROVED | `approved` (also `partially_approved`, `paid`) | Match, partial | UI has one approved label; map approved, partially_approved to APPROVED. Decide where `paid` shows. |
| Status ON HOLD | none | Missing | Add `on_hold` (or `held`) to the status check and to the generator; otherwise "which requests are on hold?" cannot be answered. |
| Rejected / cancelled / paid | exist in model | Not seen in UI | Keep. Ask whether the UI shows them (list has no tab for them). |
| Emirates ID | not on `people` (guide omits sensitive fields) | Missing | Add nullable `emirates_id` (fake, `784-YYYY-NNNNNNN-C`) as a search key only; do not echo it fully in answers (mask last digits). |
| Nationality | not on `people` | Missing | Add `nationality` (text). Enables "how many Egyptians received help?". |
| Photo / avatar | none | Missing (UI-only) | Not needed for Q&A. Add `photo_url` nullable only if the page should render it. |
| Attachments (ID card images) | `has_documents` boolean | Partial | Boolean covers "which requests have documents". No file table needed now. |
| Request reference `AssistanceReq/2025/1/7` | `purchases.reference` (P-style refs for people; request ref format per generator) | Mismatch (format) | Use the UI string as `reference` or add `request_ref`. Year is included, so keep UNIQUE. The mock shows the same value on every row, so the real counter semantics (`2025/1/7`: year / ? / seq) are unknown. |
| Submitted by (requester) | none | Missing | Add `created_by` (user). The home screen is per user ("Khalid Abdulla"), so "my requests" needs it. |
| Approved / decided by | `decided_at` only, no actor | Missing | Add `decided_by`. Manager is the approver. Lets the bot answer "who approved this?". |
| Sub Category (e.g. "Cash Assistance - Ummrah") | `subcategory` | Match | Load real subcategory names; note it is prefixed with the category. |
| Description | `description` | Match | None. |
| Assistance Amount (list/detail) | `requested_amount` / `approved_amount` | Ambiguous | Decide which one the UI shows. Medical rows show no amount; maybe the amount is hidden or NULL until approved. |
| Total Assistance (home AED 30,550) | no named metric | Missing | Define in `metrics.py`. Which statuses count (in-progress too?) and over what period (today? all?) is unknown. |
| Total Assistance Amount on profile (AED 12,500) | `total_paid_aed` | Mismatch (definition unknown) | Category amounts (5,000 + 3,500 + none) do not sum to 12,500; the total probably includes unpaid/in-progress or hidden medical. Confirm. |
| Time presets All Time / 7 / 30 / 90 days | `preset` (all_time) and `relative` (N days, rolling) | Match | Works already as `relative` 7/30/90 rolling days. Add prompt examples for "last 90 days". Custom calendar range maps to `absolute`. |
| Today / Yesterday grouping | `preset` today, yesterday | Match | Which date it groups by (created? status?) is unknown; the data model has `requested_at`. |
| Per-category count and amount on profile (4/5,000; 9/3,500; 5/-) | `cash_assistance_aed` etc. (amounts only); counts need a query | Partial | Counts are derivable by GROUP BY category on the view. Add per-category count to the metrics. Medical "-" implies medical amount can be none (zero, or unpaid). |
| Total request count (18) | `total_requests` | Match | None. Count 18 may include all statuses. |
| Request count badge on groups ("Today 5") | count of rows by `requested_date` | Match | None. |
| Beneficiary id as shown (Emirates ID) vs `P001` | `reference` P001..P006 | Mismatch | Chatbot users will say names, maybe Emirates ID. Lookup should accept both. |
| Payment Source `PV/202412/001` | none | Missing | Add nullable `payment_voucher`. Only matters if users ask "which voucher paid this?". |
| Created on `17 Dec, 24 10:23` | `requested_at` | Match | None. Times must stay Dubai local. |
| Refunds | `refunds` table | Not in UI | Keep. Not visible on any screen; do not drop. |
| Budgets | `budgets` table | Not in UI | Keep. Not visible. |
| Search (header, profile) | name lookup in Python | Match | None. |

## 6. Questions this UI implies the chatbot should answer
1. How much has Abdullah Saleem received in the last 90 days?
2. What is his total assistance amount, all time?
3. How many requests does Abdullah have, and how many are Cash, Office and Medical?
4. How much did he get in Cash versus Office?
5. Which requests are on hold?
6. Which requests are still in progress today?
7. How many requests came in today? And yesterday?
8. What is the total assistance today / this month?
9. Which requests are waiting for my approval (pending)?
10. Show George Fernandis's requests (and which are on hold).
11. How many medical requests were approved this month?
12. Who received the most assistance in the last 30 days?
13. What is the biggest Cash request this week?
14. What was the reason for Abdullah's last Cash request (description, sub category)?
15. How many beneficiaries are Egyptian? (needs nationality)
16. Who approved request AssistanceReq/2025/1/7? (needs decided_by)

## 7. Open questions for the owner
1. IN PROGRESS vs PENDING: are they two different statuses or the same one (the requester screen shows IN PROGRESS and ON HOLD where the manager screen shows PENDING for the same George Fernandis row)? What moves a request between them?
2. Are REJECTED, CANCELLED and PAID visible anywhere? There is no tab for them. Does "paid" exist as a UI state, or is APPROVED the end?
3. Does "approved" in the UI mean money was already paid out? The model separates approved from paid.
4. Profile total (AED 12,500) is not the sum of categories (5,000 + 3,500 + medical "-"). What does the total include? Why does medical show "-" for 5 requests?
5. Why do medical rows (Ali Mohammad, and the profile medical row) show no amount: not entered, hidden, or paid directly to a provider?
6. What does "Total Assistance AED 30,550" on the home screen cover (today, all time, selected date, all statuses)? "Today" shows 5 rows, but the list rows shown sum to far less.
7. Request reference `AssistanceReq/2025/1/7`: what are the three parts? It is identical on every row (mock data). Also "Created on 17 Dec, 24" does not match year 2025 in the ID.
8. Are 18 requests for one person with all statuses counted in the donut, or only successful ones?
9. Is the Office category named "Office" or "Office Help" officially? Is there a single `work` bucket for both?
10. Who are the roles: requester, manager, anything else? Can a requester see other people's requests? What actions does the manager have (approve, reject, hold, partial approve)?
11. Date chip "Today Sep, 03" and the custom-range calendar: do they filter the total and list together? The data's frozen date here is 2026-12-07.
12. Is Emirates ID a search key users will speak (voice)? Should the bot show it or mask it?
13. Is the bottom nav's 4th item (gear) settings, and is there any report or chat entry point for the assistant?
14. Do refunds or budgets ever appear in the app? Not seen in the 5 screens.

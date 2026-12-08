-- Hand-written oracle SQL over the BASE TABLES ONLY (people, purchases, refunds).
-- as_of = 2026-12-07 23:59:59 Dubai local; all dates below are literal. Header format:
-- Qnnn <kind>   where kind = value | rows | clarify
-- Half-open ranges on the raw timestamp columns: [start 00:00:00, next-day 00:00:00).

-- Q001 value
-- Ahmed Al Mansoori (P001): paid grants to date (paid_amount > 0).
SELECT COUNT(*)
FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at < '2026-12-08 00:00:00';

-- Q011 value
-- P001 average days between consecutive paid grants in 2026 (first grant has no gap).
WITH g AS (
  SELECT julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00')
SELECT ROUND(AVG(gap), 2) FROM g;

-- Q031 rows
-- Top beneficiary this year (2026-01-01 .. 2026-12-07), all ties, by gross paid AED.
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS amt
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
  GROUP BY p.person_id)
SELECT ref, amt FROM t WHERE amt = (SELECT MAX(amt) FROM t) ORDER BY ref;

-- Q032 rows
-- Top beneficiary this month (2026-12-01 .. 2026-12-07).
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS amt
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-12-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
  GROUP BY p.person_id)
SELECT ref, amt FROM t WHERE amt = (SELECT MAX(amt) FROM t) ORDER BY ref;

-- Q033 rows
-- Top beneficiary last year (2025).
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS amt
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00'
  GROUP BY p.person_id)
SELECT ref, amt FROM t WHERE amt = (SELECT MAX(amt) FROM t) ORDER BY ref;

-- Q034 rows
-- Top beneficiary last month (2026-11).
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS amt
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-11-01 00:00:00' AND p.paid_at < '2026-12-01 00:00:00'
  GROUP BY p.person_id)
SELECT ref, amt FROM t WHERE amt = (SELECT MAX(amt) FROM t) ORDER BY ref;

-- Q098 clarify
-- Everyone whose English name is exactly "Sara Al Hashimi".
SELECT reference FROM people WHERE lower(name_en) = 'sara al hashimi' ORDER BY reference;

-- Q101 clarify
-- Everyone with "Saeed" as a whole word in the English name.
SELECT reference FROM people WHERE ' ' || lower(name_en) || ' ' LIKE '% saeed %' ORDER BY reference;

-- Q004 value
-- Gross AED P001 received since registration (refunds not deducted).
SELECT COALESCE(SUM(p.paid_amount), 0)
FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at < '2026-12-08 00:00:00';

-- Q016 rows
-- P001 paid dates in 2026 with the gap in days since the previous paid grant (first is NULL).
SELECT date(p.paid_at) AS paid_date,
       CAST(julianday(date(p.paid_at))
            - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS INTEGER) AS gap_days
FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
ORDER BY p.paid_at, p.reference;

-- Q019 value
-- P002 average grant interval this year: one paid grant, so NULL.
WITH g AS (
  SELECT julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P002' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00')
SELECT ROUND(AVG(gap), 2) FROM g;

-- Q020 value
-- P003 average grant interval this year: no paid grants, so NULL.
WITH g AS (
  SELECT julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P003' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00')
SELECT ROUND(AVG(gap), 2) FROM g;

-- Q025 value
-- Gross AED P001 received this year.
SELECT COALESCE(SUM(p.paid_amount), 0)
FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q049 rows
-- Gross AED paid per month of 2026, January to the as_of month, zero for months with no grants.
WITH RECURSIVE m(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM m WHERE n < 12)
SELECT printf('2026-%02d', m.n) AS month,
       COALESCE((SELECT SUM(p.paid_amount) FROM purchases p
                 WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
                   AND substr(p.paid_at, 1, 7) = printf('2026-%02d', m.n)), 0) AS paid_aed
FROM m ORDER BY m.n;

-- Q060 contains_row
-- This year's gross paid AED by category: the cash row is ["cash", percent of the total].
SELECT 'cash', ROUND(100.0 * SUM(CASE WHEN p.category = 'cash' THEN p.paid_amount ELSE 0 END) / NULLIF(SUM(p.paid_amount), 0), 2)
FROM purchases p
WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q068 value
-- Requests decided in 2025 that were approved for less than requested (paid ones included).
SELECT COUNT(*)
FROM purchases p
WHERE p.status IN ('approved', 'paid')
  AND p.approved_amount > 0 AND p.approved_amount < p.requested_amount
  AND p.decided_at >= '2025-01-01 00:00:00' AND p.decided_at < '2026-01-01 00:00:00';

-- Q069 value
-- Approval rate in percent for requests decided this year: approved / (approved + rejected).
-- Pending and cancelled are excluded.
SELECT ROUND(100.0 * SUM(CASE WHEN p.status IN ('approved', 'paid') AND p.approved_amount > 0 THEN 1 ELSE 0 END)
       / NULLIF(SUM(CASE WHEN p.status IN ('approved', 'paid') AND p.approved_amount > 0 THEN 1
                         WHEN p.status = 'rejected' THEN 1 ELSE 0 END), 0), 2)
FROM purchases p
WHERE p.decided_at IS NOT NULL
  AND p.decided_at >= '2026-01-01 00:00:00' AND p.decided_at < '2026-12-08 00:00:00';

-- Q071 value
-- P001 gross paid: this year to date, same period last year, difference, percent change.
-- Values: [current, prior, difference, pct_change (NULL if prior is 0)].
WITH x AS (
  SELECT
    COALESCE(SUM(CASE WHEN p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00' THEN p.paid_amount END), 0) AS cur,
    COALESCE(SUM(CASE WHEN p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2025-12-08 00:00:00' THEN p.paid_amount END), 0) AS prev
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL)
SELECT cur, prev, cur - prev, ROUND(100.0 * (cur - prev) / NULLIF(prev, 0), 2) FROM x;

-- Q083 rows
-- People with at least 2 paid grants this year and an average gap under 14 days.
-- Rows: [person_reference, paid_count, avg_gap_days].
WITH g AS (
  SELECT p.person_id,
         julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (PARTITION BY p.person_id ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL
    AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00')
SELECT pe.reference, COUNT(*) AS paid_count, ROUND(AVG(g.gap), 2) AS avg_gap
FROM g JOIN people pe ON pe.id = g.person_id
GROUP BY g.person_id
HAVING COUNT(*) >= 2 AND AVG(g.gap) < 14
ORDER BY pe.reference;

-- Q095 value
-- Arabic wording; P001 paid grants to date.
SELECT COUNT(*)
FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at < '2026-12-08 00:00:00';

-- ===== Golden part 3 =====

-- Q002 value
-- P001 total requests (all statuses).
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.requested_at < '2026-12-08 00:00:00';

-- Q007 value
-- P001 first paid grant date.
SELECT MIN(date(p.paid_at)) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL;

-- Q008 value
-- P001 last paid grant date.
SELECT MAX(date(p.paid_at)) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL;

-- Q014 value
-- P001 shortest gap between paid grants in 2026.
WITH g AS (SELECT date(p.paid_at) AS d,
       CAST(julianday(date(p.paid_at)) - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS INTEGER) AS gap
FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00') SELECT MIN(gap) FROM g;

-- Q015 value
-- P001 longest gap between paid grants in 2026.
WITH g AS (SELECT date(p.paid_at) AS d,
       CAST(julianday(date(p.paid_at)) - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS INTEGER) AS gap
FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00') SELECT MAX(gap) FROM g;

-- Q021 value
-- P001 paid grants in 2026.
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q024 value
-- P001 paid grants last month (2026-11).
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-11-01 00:00:00' AND p.paid_at < '2026-12-01 00:00:00';

-- Q029 value
-- P001 requests in the last 30 days (2026-11-08 .. 2026-12-07).
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.requested_at >= '2026-11-08 00:00:00' AND p.requested_at < '2026-12-08 00:00:00';

-- Q030 value
-- P001 gross paid in the last 12 months (2025-12-08 .. 2026-12-07).
SELECT COALESCE(SUM(p.paid_amount), 0) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2025-12-08 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q036 rows
-- Most paid grants this year, all ties.
WITH t AS (
  SELECT pe.reference AS ref, COUNT(*) AS val
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
  GROUP BY p.person_id)
SELECT ref, val FROM t WHERE val = (SELECT MAX(val) FROM t) ORDER BY ref;

-- Q038 rows
-- Largest single paid grant last year (2025), all ties.
WITH t AS (
  SELECT pe.reference AS ref, MAX(p.paid_amount) AS val
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00'
  GROUP BY p.person_id)
SELECT ref, val FROM t WHERE val = (SELECT MAX(val) FROM t) ORDER BY ref;

-- Q041 value
-- Gross AED paid this year.
SELECT COALESCE(SUM(p.paid_amount), 0) FROM purchases p WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q045 value
-- Distinct people paid this year.
SELECT COUNT(DISTINCT p.person_id) FROM purchases p WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q048 rows
-- Gross AED paid per calendar year (years with grants only), by year.
SELECT CAST(substr(p.paid_at, 1, 4) AS INTEGER) AS y, SUM(p.paid_amount) FROM purchases p WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL GROUP BY y ORDER BY y;

-- Q052 value
-- P001 medical paid grants, lifetime.
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.category = 'medical';

-- Q054 rows_unordered
-- P001 paid count and gross AED per category (most grants first, category as tie-break).
SELECT p.category, COUNT(*), SUM(p.paid_amount) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL GROUP BY p.category ORDER BY COUNT(*) DESC, p.category;

-- Q061 value
-- Requests pending right now.
SELECT COUNT(*) FROM purchases WHERE status = 'pending';

-- Q062 value
-- AED requested in pending requests.
SELECT COALESCE(SUM(requested_amount), 0) FROM purchases WHERE status = 'pending';

-- Q066 value
-- AED approved but not yet paid (valid approvals only).
SELECT COALESCE(SUM(approved_amount - paid_amount), 0) FROM purchases WHERE status IN ('approved', 'paid') AND approved_amount > 0 AND decided_at IS NOT NULL;

-- Q079 rows
-- Month of 2026 with the highest gross paid AED, all ties.
WITH t AS (SELECT substr(p.paid_at, 1, 7) AS m, SUM(p.paid_amount) AS amt FROM purchases p WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00' GROUP BY m)
SELECT m, amt FROM t WHERE amt = (SELECT MAX(amt) FROM t) ORDER BY m;

-- Q080 rows
-- P001 paid count and gross AED per calendar year.
SELECT CAST(substr(p.paid_at, 1, 4) AS INTEGER) AS y, COUNT(*), SUM(p.paid_amount) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL GROUP BY y ORDER BY y;

-- Q087 value
-- P001 AED refunded in total.
SELECT COALESCE(SUM(f.amount), 0) FROM refunds f JOIN purchases p ON p.id = f.purchase_id JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND f.refunded_at < '2026-12-08 00:00:00';

-- Q088 value
-- P001 net AED after refunds (gross paid minus refunds).
SELECT (SELECT COALESCE(SUM(p.paid_amount), 0) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL)
     - (SELECT COALESCE(SUM(f.amount), 0) FROM refunds f JOIN purchases p ON p.id = f.purchase_id JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND f.refunded_at < '2026-12-08 00:00:00');

-- Q090 value
-- Medical grants paid this year: [gross, refunded, net].
WITH m AS (SELECT p.id, p.paid_amount FROM purchases p WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.category = 'medical' AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'),
r AS (SELECT COALESCE(SUM(f.amount), 0) AS refunded FROM refunds f WHERE f.purchase_id IN (SELECT id FROM m) AND f.refunded_at < '2026-12-08 00:00:00')
SELECT (SELECT COALESCE(SUM(paid_amount), 0) FROM m), r.refunded, (SELECT COALESCE(SUM(paid_amount), 0) FROM m) - r.refunded FROM r;

-- Q091 value
-- Follow-up of Q001 (P001): paid grants last year (2025).
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00';

-- Q092 value
-- Follow-up of Q004 (P001 gross): gross paid this year only.
SELECT COALESCE(SUM(p.paid_amount), 0) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00';

-- Q093 value
-- Follow-up of Q001 (P001): average days between paid grants this year.
WITH g AS (
  SELECT julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00')
SELECT ROUND(AVG(gap), 2) FROM g;

-- Q094 value
-- Follow-up chain Q001 > Q093 > Q094: average gap between P001's MEDICAL paid grants this year.
WITH g AS (
  SELECT julianday(date(p.paid_at))
         - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS gap
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00' AND p.category = 'medical')
SELECT ROUND(AVG(gap), 2) FROM g;

-- Q096 rows
-- Arabic: top beneficiary this month (2026-12), all ties.
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS val
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-12-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
  GROUP BY p.person_id)
SELECT ref, val FROM t WHERE val = (SELECT MAX(val) FROM t) ORDER BY ref;

-- Q097 value
-- Arabic: P001 average days between paid grants in 2026.
WITH g AS (SELECT date(p.paid_at) AS d,
       CAST(julianday(date(p.paid_at)) - julianday(date(LAG(p.paid_at) OVER (ORDER BY p.paid_at, p.reference))) AS INTEGER) AS gap
FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P001' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00') SELECT ROUND(AVG(gap), 2) FROM g;

-- Q099 value
-- P004 paid grants, lifetime (known person, zero).
SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id = p.person_id WHERE pe.reference = 'P004' AND p.paid_amount > 0 AND p.paid_at IS NOT NULL;


-- Q102 rows_unordered
-- P001 vs P002, cash + medical, paid in 2025; a named person with nothing still shows 0.
SELECT pe.reference, COALESCE(SUM(p.paid_amount), 0)
FROM people pe LEFT JOIN purchases p ON p.person_id = pe.id AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.category IN ('cash', 'medical')
  AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00'
WHERE pe.reference IN ('P001', 'P002') GROUP BY pe.reference;

-- Q103 value
-- P001 + P008 combined paid in 2025.
SELECT SUM(p.paid_amount) FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference IN ('P001', 'P008') AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00';

-- Q104 rows_unordered
-- P007 vs P008 paid grants this year (2026-01-01 .. as_of).
SELECT pe.reference, COUNT(p.id)
FROM people pe LEFT JOIN purchases p ON p.person_id = pe.id AND p.paid_amount > 0 AND p.paid_at IS NOT NULL
  AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
WHERE pe.reference IN ('P007', 'P008') GROUP BY pe.reference;

-- Q105 rows_unordered
-- P001 + P002 combined, paid this year, by category.
SELECT p.category, SUM(p.paid_amount) FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference IN ('P001', 'P002') AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2026-01-01 00:00:00' AND p.paid_at < '2026-12-08 00:00:00'
GROUP BY p.category;

-- Q106 rows_unordered
-- P007 vs P008 requests submitted in 2024 for office or cash (several people, no "together": one row each).
SELECT pe.reference, COUNT(p.id)
FROM people pe LEFT JOIN purchases p ON p.person_id = pe.id AND p.category IN ('office', 'cash')
  AND p.requested_at >= '2024-01-01 00:00:00' AND p.requested_at < '2025-01-01 00:00:00'
WHERE pe.reference IN ('P007', 'P008') GROUP BY pe.reference;

-- Q107 value
-- Arabic: P001 + P003 combined paid in 2024.
SELECT SUM(p.paid_amount) FROM purchases p JOIN people pe ON pe.id = p.person_id
WHERE pe.reference IN ('P001', 'P003') AND p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2024-01-01 00:00:00' AND p.paid_at < '2025-01-01 00:00:00';

-- Q108 value
-- Asked right after Q001 (Ahmed): a fresh question, so everyone. Divorced women = distinct female people with a divorced-tagged request.
SELECT COUNT(DISTINCT pe.id) FROM purchases p JOIN people pe ON pe.id = p.person_id
JOIN request_tags t ON t.request_id = p.id
WHERE t.tag = 'divorced' AND pe.gender = 'female';

-- Q109 rows
-- Asked right after Q001: top paid beneficiary in 2025 over everyone, all ties.
WITH t AS (
  SELECT pe.reference AS ref, SUM(p.paid_amount) AS val
  FROM purchases p JOIN people pe ON pe.id = p.person_id
  WHERE p.paid_amount > 0 AND p.paid_at IS NOT NULL AND p.paid_at >= '2025-01-01 00:00:00' AND p.paid_at < '2026-01-01 00:00:00'
  GROUP BY p.person_id)
SELECT ref, val FROM t WHERE val = (SELECT MAX(val) FROM t) ORDER BY ref;

"""BLIND TEST SET (T01-T10): written before the views+glossary library was built. Never tune against these.
(kind, question, oracle sql). as_of 2026-12-07 23:59:59."""
TEST = [
 ("T01", "value", "What was the total amount refunded in 2026?",
  "SELECT SUM(amount) FROM refunds WHERE refunded_at>='2026-01-01 00:00:00' AND refunded_at<'2026-12-08 00:00:00'"),
 ("T02", "value", "How many cash requests submitted in 2025 were rejected?",
  "SELECT COUNT(*) FROM purchases WHERE category='cash' AND status='rejected' AND requested_at>='2025-01-01 00:00:00' AND requested_at<'2026-01-01 00:00:00'"),
 ("T03", "rows", "Who received the most money in medical grants in 2024, and how much did they get?",
  """SELECT pe.reference, SUM(p.paid_amount) s FROM purchases p JOIN people pe ON pe.id=p.person_id WHERE p.category='medical' AND p.paid_amount>0
     AND p.paid_at>='2024-01-01 00:00:00' AND p.paid_at<'2025-01-01 00:00:00' GROUP BY pe.id ORDER BY s DESC, pe.reference LIMIT 1"""),
 ("T04", "value", "For requests submitted in 2025 that ended up approved or paid, what was the average number of whole calendar days between the request date and the decision date?",
  """SELECT ROUND(AVG(julianday(date(decided_at))-julianday(date(requested_at))),2) FROM purchases WHERE status IN ('approved','paid')
     AND requested_at>='2025-01-01 00:00:00' AND requested_at<'2026-01-01 00:00:00'"""),
 ("T05", "value", "How many pending requests have been waiting for more than 60 days?",
  "SELECT COUNT(*) FROM purchases WHERE status='pending' AND julianday('2026-12-07')-julianday(date(requested_at))>60"),
 ("T06", "value", "What is the net assistance (paid minus refunded) of the office grants that were paid in 2025?",
  """SELECT SUM(p.paid_amount)-COALESCE((SELECT SUM(r.amount) FROM refunds r WHERE r.purchase_id IN
       (SELECT id FROM purchases WHERE category='office' AND paid_amount>0 AND paid_at>='2025-01-01 00:00:00' AND paid_at<'2026-01-01 00:00:00')),0)
     FROM purchases p WHERE p.category='office' AND p.paid_amount>0 AND p.paid_at>='2025-01-01 00:00:00' AND p.paid_at<'2026-01-01 00:00:00'"""),
 ("T07", "value", "How many registered people have never had a request approved or paid?",
  "SELECT COUNT(*) FROM people WHERE id NOT IN (SELECT person_id FROM purchases WHERE status IN ('approved','paid'))"),
 ("T08", "rows", "What is the largest single paid amount in 2026, and who received it?",
  """SELECT pe.reference, p.paid_amount FROM purchases p JOIN people pe ON pe.id=p.person_id WHERE p.paid_amount>0
     AND p.paid_at>='2026-01-01 00:00:00' AND p.paid_at<'2026-12-08 00:00:00' ORDER BY p.paid_amount DESC, pe.reference LIMIT 1"""),
 ("T09", "rows_unordered", "How many requests were submitted in each category in 2026?",
  """SELECT category, COUNT(*) FROM purchases WHERE requested_at>='2026-01-01 00:00:00' AND requested_at<'2026-12-08 00:00:00' GROUP BY category"""),
 ("T10", "rows", "Which subcategory had the highest total requested amount in 2025, and what was the total?",
  """SELECT subcategory, SUM(requested_amount) s FROM purchases WHERE requested_at>='2025-01-01 00:00:00' AND requested_at<'2026-01-01 00:00:00'
     GROUP BY subcategory ORDER BY s DESC, subcategory LIMIT 1"""),
]

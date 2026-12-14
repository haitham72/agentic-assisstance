"""10 fresh questions (never used in golden/holdout/prompt) + hand-written ground-truth SQL.
as_of = 2026-12-07 23:59:59. 'grant' = paid grant (paid_amount > 0). Kinds follow golden/expected.json."""
NEW = [
 ("N01", "rows", "Which category had the highest total amount paid in 2025, and how much was it?",
  """SELECT category, SUM(paid_amount) s FROM purchases WHERE paid_amount>0 AND paid_at>='2025-01-01 00:00:00' AND paid_at<'2026-01-01 00:00:00'
     GROUP BY category ORDER BY s DESC LIMIT 1"""),
 ("N02", "value", "How many different people had at least one rejected request in 2026?",
  """SELECT COUNT(DISTINCT person_id) FROM purchases WHERE status='rejected' AND requested_at>='2026-01-01 00:00:00' AND requested_at<'2026-12-08 00:00:00'"""),
 ("N03", "value", "What is the average approved amount of medical requests that were decided in 2025 and ended up approved or paid?",
  """SELECT ROUND(AVG(approved_amount),2) FROM purchases WHERE category='medical' AND status IN ('approved','paid')
     AND decided_at>='2025-01-01 00:00:00' AND decided_at<'2026-01-01 00:00:00'"""),
 ("N04", "rows", "Who are the three people with the most money refunded in total, and how much each?",
  """SELECT pe.reference, SUM(r.amount) s FROM refunds r JOIN purchases p ON p.id=r.purchase_id JOIN people pe ON pe.id=p.person_id
     GROUP BY pe.id ORDER BY s DESC, pe.reference LIMIT 3"""),
 ("N05", "value", "How many requests did Reem Al Neyadi (P054) submit in 2025?",
  """SELECT COUNT(*) FROM purchases p JOIN people pe ON pe.id=p.person_id WHERE pe.reference='P054'
     AND p.requested_at>='2025-01-01 00:00:00' AND p.requested_at<'2026-01-01 00:00:00'"""),
 ("N06", "value", "What percentage of the requests submitted in 2025 ended with status paid?",
  """SELECT ROUND(100.0*SUM(status='paid')/COUNT(*),2) FROM purchases WHERE requested_at>='2025-01-01 00:00:00' AND requested_at<'2026-01-01 00:00:00'"""),
 ("N07", "rows", "Which month of 2025 received the most new requests, and how many?",
  """SELECT strftime('%Y-%m',requested_at) m, COUNT(*) c FROM purchases WHERE requested_at>='2025-01-01 00:00:00' AND requested_at<'2026-01-01 00:00:00'
     GROUP BY m ORDER BY c DESC, m LIMIT 1"""),
 ("N08", "rows", "Compare the office assistance paid in the first half of 2026 (January to June) with the paid amount from July until now.",
  """SELECT SUM(CASE WHEN paid_at<'2026-07-01 00:00:00' THEN paid_amount ELSE 0 END),
            SUM(CASE WHEN paid_at>='2026-07-01 00:00:00' THEN paid_amount ELSE 0 END)
     FROM purchases WHERE category='office' AND paid_amount>0 AND paid_at>='2026-01-01 00:00:00' AND paid_at<'2026-12-08 00:00:00'"""),
 ("N09", "rows", "Which paid grant had the longest wait between the request date and the payment date, who got it, and how many days was the wait?",
  """SELECT pe.reference, CAST(julianday(date(p.paid_at))-julianday(date(p.requested_at)) AS INTEGER) d
     FROM purchases p JOIN people pe ON pe.id=p.person_id WHERE p.paid_amount>0 AND p.paid_at IS NOT NULL ORDER BY d DESC, p.reference LIMIT 1"""),
 ("N10", "value", "How many people received at least one paid grant in 2024 and also at least one in 2025?",
  """SELECT COUNT(*) FROM (SELECT person_id FROM purchases WHERE paid_amount>0
       AND ((paid_at>='2024-01-01 00:00:00' AND paid_at<'2025-01-01 00:00:00') OR (paid_at>='2025-01-01 00:00:00' AND paid_at<'2026-01-01 00:00:00'))
     GROUP BY person_id HAVING SUM(paid_at<'2025-01-01 00:00:00')>0 AND SUM(paid_at>='2025-01-01 00:00:00')>0)"""),
]

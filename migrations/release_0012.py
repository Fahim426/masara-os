"""SQL shared by revision 0012 and its application readers. Keep this revision immutable."""
BANK_GAPS = """
WITH activity AS (
    SELECT l.account_id, MIN(j.effective_date) first_day FROM journal_lines l
    JOIN journal_entries j ON j.id=l.entry_id GROUP BY l.account_id
    UNION ALL SELECT account_id, MIN(start_date) FROM bank_statements GROUP BY account_id
), spans AS (
    SELECT a.id, a.code, GREATEST(:start, MIN(h.first_day)) lo FROM accounts a
    JOIN activity h ON h.account_id=a.id WHERE a.control='bank'
    GROUP BY a.id,a.code HAVING lo <= :end
), boundaries AS (
    SELECT id, code, lo day_ FROM spans
    UNION ALL SELECT a.id,a.code,DATE_ADD(s.end_date, INTERVAL 1 DAY) FROM spans a
    JOIN bank_statements s ON s.account_id=a.id AND s.status='finalized'
    WHERE s.end_date BETWEEN a.lo AND DATE_SUB(:end, INTERVAL 1 DAY)
)
SELECT code,MIN(day_) first_gap FROM (
    SELECT b.code,b.day_ FROM boundaries b WHERE NOT EXISTS (
        SELECT 1 FROM bank_statements s WHERE s.account_id=b.id AND s.status='finalized'
        AND b.day_ BETWEEN s.start_date AND s.end_date)
    UNION ALL SELECT a.code,GREATEST(a.lo,s.start_date) FROM spans a JOIN bank_statements s
        ON s.account_id=a.id AND s.status='open' AND s.start_date<=:end AND s.end_date>=a.lo
) gaps GROUP BY code
"""

# A new posting or reversal of an opening invalidates every earlier sign-off.
OPENING_STATE = """
SELECT COALESCE(MAX(e.id),0) AS last_change,
       COUNT(CASE WHEN e.kind='opening' AND r.id IS NULL THEN 1 END) AS live,
       COUNT(CASE WHEN e.kind='opening' AND r.id IS NULL AND e.effective_date>p.cutover_date THEN 1 END) AS late
FROM finance_events e JOIN journal_entries j ON j.event_id=e.id
JOIN company_profile p ON p.id=1
LEFT JOIN finance_events original ON original.id=e.reverses
LEFT JOIN (finance_events r JOIN journal_entries jr ON jr.event_id=r.id) ON r.reverses=e.id
WHERE e.kind='opening' OR original.kind='opening'
"""

READINESS = f"""
SELECT p.cutover_date,
       (SELECT COUNT(*)=4 AND SUM(email IN ('shahin@masaraai.com','fahim@masaraai.com','abner@masaraai.com','hafiz@masaraai.com')
           AND founder=1 AND admin=0)=4 FROM users WHERE active=1)
        AND EXISTS (SELECT 1 FROM finance_seat s JOIN users u ON s.holder=u.id WHERE s.id=1 AND u.email='shahin@masaraai.com') roster_ok,
       NOT EXISTS(SELECT 1 FROM users WHERE active=1 AND (password_initial=1 OR mfa_enabled=0)) identities_ok,
       (p.cutover_date IS NOT NULL AND TRIM(p.tax_policy_ref)<>'' AND TRIM(p.legal_name)<>''
        AND TRIM(p.address)<>'' AND TRIM(p.country)<>'') statutory_ok,
       (o.late=0 AND EXISTS (SELECT 1 FROM opening_reviews v WHERE v.profile_version=p.version
         AND v.last_change=o.last_change AND v.zero_opening=(o.live=0))) openings_ok,
       NOT EXISTS (SELECT 1 FROM advance_history_issues) advances_ok
FROM company_profile p CROSS JOIN ({OPENING_STATE}) o WHERE p.id=1
"""


ADVANCE_EXCEPTIONS = """
        SELECT l.id, GREATEST(0,l.debit-COALESCE(SUM(IF(s.effective_date<=j.effective_date,
                    IF(s.reverses IS NULL,s.amount,-s.amount),0)),0)) short_at_posting,
               COALESCE(MAX(s.event_id=j.event_id AND s.actor<>j.posted_by),0) differing_actor
        FROM journal_lines l JOIN accounts a ON a.id=l.account_id JOIN journal_entries j ON j.id=l.entry_id
        LEFT JOIN settlements s ON s.debit_line=l.id WHERE a.control='advance' AND l.debit>0
        GROUP BY l.id,l.debit,j.effective_date,j.event_id,j.posted_by
        HAVING short_at_posting>0 OR differing_actor>0
"""

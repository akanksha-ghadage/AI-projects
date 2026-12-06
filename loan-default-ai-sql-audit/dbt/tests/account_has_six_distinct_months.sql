select account_id
from {{ ref('account_month_activity') }}
group by account_id
having count(*) <> 6
   or count(distinct activity_month) <> 6
   or min(activity_month) <> date '2005-04-01'
   or max(activity_month) <> date '2005-09-01'
   or count(*) filter (where extract(day from activity_month) <> 1) <> 0

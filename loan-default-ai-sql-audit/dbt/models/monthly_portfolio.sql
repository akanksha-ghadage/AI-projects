select
    activity_month,
    count(*) as account_months,
    count(*) filter (where delayed) as delayed_account_months,
    sum(bill_amount_ntd) as total_bill_ntd,
    sum(payment_amount_ntd) as total_paid_ntd,
    sum(bill_amount_ntd) filter (where bill_amount_ntd > 0) as total_positive_bills_ntd,
    count(*) filter (where bill_amount_ntd > 0) as positive_bill_months
from {{ ref('account_month_activity') }}
group by activity_month

select
    bills.account_id,
    bills.activity_month,
    bills.bill_amount_ntd,
    payments.payment_amount_ntd,
    coalesce(delays.delay_code, 0) as positive_delay_code,
    coalesce(delays.delay_code > 0, false) as delayed
from {{ source('uci', 'bills') }} as bills
inner join {{ source('uci', 'payments') }} as payments using (account_id, activity_month)
left join {{ source('uci', 'positive_delays') }} as delays using (account_id, activity_month)

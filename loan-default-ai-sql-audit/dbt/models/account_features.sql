with history as (
    select
        account_id,
        count(*) filter (where delayed) as delayed_months,
        max(positive_delay_code) as max_delay_code,
        count(*) filter (where delayed and activity_month < date '2005-09-01') as apr_aug_delayed_months,
        bool_or(delayed) filter (where activity_month = date '2005-09-01') as september_delayed,
        count(*) filter (where payment_amount_ntd = 0) as zero_payment_months,
        max(payment_amount_ntd) filter (where activity_month = date '2005-09-01') as september_payment_ntd,
        max(bill_amount_ntd) filter (where activity_month = date '2005-09-01') as september_bill_ntd,
        sum(payment_amount_ntd) as total_paid_ntd,
        sum(bill_amount_ntd) as total_bill_ntd,
        sum(bill_amount_ntd) filter (where bill_amount_ntd > 0) as total_positive_bills_ntd,
        count(*) filter (where bill_amount_ntd > 0) as positive_bill_months
    from {{ ref('account_month_activity') }}
    group by account_id
)
select
    a.account_id,
    a.credit_limit_ntd,
    case
        when a.credit_limit_ntd < 50000 then 'Under 50k'
        when a.credit_limit_ntd < 100000 then '50k to under 100k'
        when a.credit_limit_ntd < 200000 then '100k to under 200k'
        else '200k and above'
    end as limit_band,
    case
        when h.delayed_months = 0 then '0 months'
        when h.delayed_months = 1 then '1 month'
        when h.delayed_months = 2 then '2 months'
        else '3+ months'
    end as delay_band,
    case
        when h.september_bill_ntd < 0 then 'Negative'
        when h.september_bill_ntd = 0 then 'Zero'
        else 'Positive'
    end as september_bill_sign,
    y.default_next_month,
    h.* exclude (account_id)
from {{ source('uci', 'accounts') }} as a
inner join {{ source('uci', 'outcomes') }} as y using (account_id)
inner join history as h using (account_id)

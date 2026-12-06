with observed as (
    select sum(account_months) as n, sum(delayed_account_months) as delayed_months
    from {{ ref('monthly_portfolio') }}
), expected as (
    select count(*) as n, count(*) filter (where delayed) as delayed_months
    from {{ ref('account_month_activity') }}
)
select observed.*
from observed cross join expected
where observed.n <> expected.n or observed.delayed_months <> expected.delayed_months

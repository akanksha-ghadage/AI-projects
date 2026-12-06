select *
from {{ ref('account_features') }}
where default_next_month not in (0, 1)
   or delayed_months not between 0 and 6
   or max_delay_code not between 0 and 9
   or (delayed_months = 0) <> (max_delay_code = 0)
   or apr_aug_delayed_months + cast(september_delayed as integer) <> delayed_months
